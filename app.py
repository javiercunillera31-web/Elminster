import streamlit as st
import tempfile
import os
import time
from pathlib import Path
import streamlit.components.v1 as components

components.html(
    """
    <link rel="manifest" href="manifest.json">
    <link rel="apple-touch-icon" href="elminster_icon.jpg">
    """,
    height=0,
)

from book_translator import (
    extract_pdf_text,
    extract_epub_text,
    chunk_text,
    translate_chunks,
    create_simple_epub,
    OCR_AVAILABLE,
)

st.set_page_config(
    page_title="Elminster",
    page_icon="elminster_icon.jpg",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.title("📚 Elminster")
st.markdown("**El Sabio de Shadowdale** — Traductor de libros y textos arcanos (PDF / EPUB)")

# Sidebar
with st.sidebar:
    st.header("Configuración")
    source_lang = st.selectbox("Idioma origen", ["en", "es", "fr", "de", "it", "pt", "auto"], index=0)
    target_lang = st.selectbox("Idioma destino", ["es", "en", "fr", "de", "it", "pt"], index=0)
    use_ocr = st.checkbox("Usar OCR (para PDFs escaneados)", value=False, disabled=not OCR_AVAILABLE)
    output_format = st.radio("Formato de salida", ["Texto (.txt)", "EPUB simplificado"])
    if not OCR_AVAILABLE:
        st.info("OCR no disponible en este entorno.")

uploaded = st.file_uploader(
    "Sube un archivo PDF o EPUB",
    type=["pdf", "epub", "txt"],
    help="Puedes arrastrar el archivo o seleccionarlo desde tu móvil/PC",
)

if uploaded is not None:
    st.info(f"Archivo: **{uploaded.name}** ({uploaded.size / 1024:.1f} KB)")

    if st.button("🚀 Traducir libro", type="primary"):
        with st.spinner("Procesando... esto puede tardar varios minutos en libros largos."):
            # Guardar temporal
            suffix = Path(uploaded.name).suffix.lower()
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(uploaded.getvalue())
                tmp_path = tmp.name

            try:
                # Extraer
                if suffix == ".pdf":
                    text = extract_pdf_text(tmp_path, use_ocr=use_ocr)
                elif suffix == ".epub":
                    text = extract_epub_text(tmp_path)
                else:
                    text = uploaded.getvalue().decode("utf-8", errors="ignore")

                if not text.strip():
                    st.error("No se extrajo texto. Si es un PDF escaneado, activa OCR.")
                    st.stop()

                st.success(f"Texto extraído: **{len(text):,}** caracteres")

                # Chunks y traducción
                chunks = chunk_text(text)
                st.info(f"Dividido en {len(chunks)} bloques. Traduciendo...")

                with st.spinner("Traduciendo (puede tardar varios minutos)..."):
                    translated_chunks = translate_chunks(chunks, source_lang, target_lang, delay=1.2)
                    translated_text = "\n\n".join(translated_chunks)

                # Descargar
                st.subheader("Resultado")
                st.text_area("Vista previa (primeros 2000 caracteres)", translated_text[:2000], height=300)

                if output_format == "Texto (.txt)":
                    st.download_button(
                        label="📥 Descargar traducción (.txt)",
                        data=translated_text.encode("utf-8"),
                        file_name=Path(uploaded.name).stem + "_traducido.txt",
                        mime="text/plain",
                    )
                else:
                    # Crear EPUB temporal
                    epub_path = tmp_path + "_out.epub"
                    create_simple_epub(
                        title=Path(uploaded.name).stem,
                        author="Traducción automática",
                        translated_text=translated_text,
                        output_path=epub_path,
                    )
                    with open(epub_path, "rb") as f:
                        st.download_button(
                            label="📥 Descargar EPUB traducido",
                            data=f.read(),
                            file_name=Path(uploaded.name).stem + "_traducido.epub",
                            mime="application/epub+zip",
                        )
                    os.unlink(epub_path)

                st.balloons()
                st.success("¡Traducción completada!")

            except Exception as e:
                st.error(f"Error: {e}")
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)

st.markdown("---")
st.caption(
    "Usa Google Translate a través de deep-translator. "
    "Ideal para uso personal. Respeta los derechos de autor de los libros."
)
