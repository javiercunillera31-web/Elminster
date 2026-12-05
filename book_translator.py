#!/usr/bin/env python3
"""
Book Translator - Traduce libros PDF/EPUB largos de un idioma a otro.
Usa deep-translator (Google Translate) con chunking inteligente.
"""

import argparse
import time
import re
from pathlib import Path
from typing import List, Optional

import pdfplumber
from pypdf import PdfReader
import ebooklib
from ebooklib import epub
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator
from tqdm import tqdm

try:
    import pytesseract
    from pdf2image import convert_from_path
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False


def chunk_text(text: str, max_chars: int = 4500) -> List[str]:
    """Divide el texto en chunks respetando párrafos cuando sea posible."""
    if len(text) <= max_chars:
        return [text]
    
    chunks = []
    paragraphs = re.split(r'\n\s*\n', text)
    current = ""
    
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        if len(current) + len(para) + 2 <= max_chars:
            current += ("\n\n" if current else "") + para
        else:
            if current:
                chunks.append(current)
            # Si un párrafo es demasiado largo, lo partimos por oraciones
            if len(para) > max_chars:
                sentences = re.split(r'(?<=[.!?])\s+', para)
                sub = ""
                for sent in sentences:
                    if len(sub) + len(sent) + 1 <= max_chars:
                        sub += (" " if sub else "") + sent
                    else:
                        if sub:
                            chunks.append(sub)
                        sub = sent
                current = sub
            else:
                current = para
    if current:
        chunks.append(current)
    return chunks


def translate_chunks(chunks: List[str], source: str, target: str, delay: float = 1.5) -> List[str]:
    """Traduce lista de chunks. Usa batch cuando es posible y pausas para evitar rate limits."""
    translator = GoogleTranslator(source=source, target=target)
    translated = []
    batch_size = 5  # Traducir de a 5 para ser más eficiente

    for i in tqdm(range(0, len(chunks), batch_size), desc="Traduciendo"):
        batch = chunks[i:i + batch_size]
        try:
            results = translator.translate_batch(batch)
            translated.extend(results)
        except Exception as e:
            print(f"\nError en batch, intentando uno a uno: {e}")
            for chunk in batch:
                try:
                    result = translator.translate(chunk)
                    translated.append(result if result else chunk)
                except Exception:
                    translated.append(chunk)
                time.sleep(delay)
        time.sleep(delay)
    return translated


def extract_pdf_text(path: str, use_ocr: bool = False) -> str:
    """Extrae texto de PDF. Si use_ocr=True intenta OCR en páginas con poco texto."""
    text_parts = []
    
    # Primero intentar extracción normal
    try:
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text() or ""
                if use_ocr and OCR_AVAILABLE and len(page_text.strip()) < 50:
                    # OCR de esta página
                    try:
                        images = convert_from_path(path, first_page=page.page_number, last_page=page.page_number)
                        if images:
                            ocr_text = pytesseract.image_to_string(images[0], lang='eng+spa')
                            page_text = ocr_text
                    except Exception:
                        pass
                text_parts.append(page_text)
    except Exception as e:
        print(f"pdfplumber falló, intentando pypdf: {e}")
        reader = PdfReader(path)
        for page in reader.pages:
            text_parts.append(page.extract_text() or "")
    
    return "\n\n".join(text_parts)


def extract_epub_text(path: str) -> str:
    """Extrae texto de EPUB preservando capítulos."""
    book = epub.read_epub(path)
    texts = []
    for item in book.get_items():
        if item.get_type() == ebooklib.ITEM_DOCUMENT:
            soup = BeautifulSoup(item.get_content(), "lxml")
            # Eliminar scripts y estilos
            for tag in soup(["script", "style"]):
                tag.decompose()
            text = soup.get_text(separator="\n", strip=True)
            if text:
                texts.append(text)
    return "\n\n".join(texts)


def create_simple_epub(title: str, author: str, translated_text: str, output_path: str):
    """Crea un EPUB simple con el texto traducido."""
    book = epub.EpubBook()
    book.set_identifier("translated-book")
    book.set_title(title or "Libro Traducido")
    book.set_language("es")
    book.add_author(author or "Traducido automáticamente")

    # Dividir en capítulos aproximados por longitud
    chapters = []
    chunks = chunk_text(translated_text, max_chars=8000)
    for i, chunk in enumerate(chunks, 1):
        c = epub.EpubHtml(title=f"Capítulo {i}", file_name=f"chap_{i}.xhtml", lang="es")
        # Convertir saltos de línea a párrafos
        paragraphs = chunk.split("\n\n")
        html_content = "".join(f"<p>{p.replace(chr(10), '<br/>')}</p>" for p in paragraphs if p.strip())
        c.content = f"<h1>Capítulo {i}</h1>{html_content}"
        book.add_item(c)
        chapters.append(c)

    book.toc = chapters
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"] + chapters

    epub.write_epub(output_path, book)


def translate_file(
    input_path: str,
    output_path: Optional[str] = None,
    source: str = "en",
    target: str = "es",
    use_ocr: bool = False,
    create_epub: bool = False,
) -> str:
    """Función principal: traduce un archivo PDF o EPUB."""
    path = Path(input_path)
    suffix = path.suffix.lower()

    print(f"Extrayendo texto de {path.name}...")
    if suffix == ".pdf":
        text = extract_pdf_text(str(path), use_ocr=use_ocr)
    elif suffix == ".epub":
        text = extract_epub_text(str(path))
    else:
        # Archivo de texto plano
        text = path.read_text(encoding="utf-8", errors="ignore")

    if not text.strip():
        raise ValueError("No se pudo extraer texto del archivo. ¿Es un PDF escaneado? Prueba con --ocr")

    print(f"Texto extraído: {len(text):,} caracteres")
    chunks = chunk_text(text)
    print(f"Dividido en {len(chunks)} bloques")

    translated_chunks = translate_chunks(chunks, source, target)
    translated_text = "\n\n".join(translated_chunks)

    if output_path is None:
        output_path = str(path.with_stem(path.stem + "_traducido").with_suffix(".txt"))

    if create_epub or output_path.endswith(".epub"):
        create_simple_epub(
            title=path.stem,
            author="Traducción automática",
            translated_text=translated_text,
            output_path=output_path if output_path.endswith(".epub") else output_path.replace(".txt", ".epub"),
        )
        print(f"EPUB guardado en: {output_path}")
    else:
        Path(output_path).write_text(translated_text, encoding="utf-8")
        print(f"Texto traducido guardado en: {output_path}")

    return translated_text


def main():
    parser = argparse.ArgumentParser(description="Traduce libros PDF/EPUB")
    parser.add_argument("input", help="Archivo de entrada (PDF, EPUB o TXT)")
    parser.add_argument("--output", "-o", help="Archivo de salida")
    parser.add_argument("--source", "-s", default="en", help="Idioma origen (default: en)")
    parser.add_argument("--target", "-t", default="es", help="Idioma destino (default: es)")
    parser.add_argument("--ocr", action="store_true", help="Usar OCR en PDFs escaneados")
    parser.add_argument("--epub", action="store_true", help="Generar EPUB en lugar de TXT")
    args = parser.parse_args()

    translate_file(
        args.input,
        output_path=args.output,
        source=args.source,
        target=args.target,
        use_ocr=args.ocr,
        create_epub=args.epub,
    )


if __name__ == "__main__":
    main()
