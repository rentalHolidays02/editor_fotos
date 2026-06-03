import zipfile
import os
from io import BytesIO
from flask import Flask, render_template, request, redirect, session, send_file, url_for
from PIL import Image, ImageOps, ImageDraw, ImageFont
import pillow_heif

# Soporte para HEIC (iPhone)
pillow_heif.register_heif_opener()

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 2000 * 1024 * 1024
app.secret_key = "admin123"

# --- CAMBIO AQUÍ: EXTENSIÓN .PNG ---
LOGO_PATH = os.path.join('static', 'fotodefintiva3.png')

USUARIOS_PERMITIDOS = {
    "Cristobal": "Rental123!",
    "Alex": "Rental123!"
}


@app.route('/')
def index():
    if 'logueado' in session:
        return render_template('index.html', nombre=session.get('usuario_nombre', 'Usuario'))
    return redirect(url_for('login_page'))


@app.route('/login_page')
def login_page():
    return render_template('login.html')


@app.route('/login', methods=['POST'])
def login():
    user = request.form.get('usuario')
    password = request.form.get('password')
    if user in USUARIOS_PERMITIDOS and USUARIOS_PERMITIDOS[user] == password:
        session['logueado'] = True
        session['usuario_nombre'] = user
        return redirect(url_for('index'))
    return "Error: Credenciales incorrectas", 401


@app.route('/logout')
def logout():
    session.pop('logueado', None)
    return redirect(url_for('login_page'))


@app.route('/procesar', methods=['POST'])
def procesar():
    if 'logueado' not in session:
        return redirect(url_for('login_page'))

    file_zip = request.files.get('zip_fotos')
    if not file_zip:
        return "Error: No hay archivo", 400

    # 1. CARGA DEL LOGO PNG (Sin borrar negros innecesariamente)
    try:
        # Abrimos el PNG y nos aseguramos de que tenga canal Alpha
        logo_org = Image.open(LOGO_PATH).convert("RGBA")

        # Opcional: Recortar bordes transparentes sobrantes para que el margen de 5 sea real
        bbox = logo_org.getbbox()
        if bbox:
            logo_org = logo_org.crop(bbox)
    except Exception as e:
        return f"Error: No se encontró el logo en {LOGO_PATH}", 500

    # 2. PROCESADO DE FOTOS
    memory_zip = BytesIO()
    fotos_procesadas = 0

    with zipfile.ZipFile(memory_zip, 'w') as z_out:
        with zipfile.ZipFile(file_zip, 'r') as z_in:
            for nombre in z_in.namelist():
                nombre_lower = nombre.lower()
                # Aceptamos JPG, PNG y los HEIC de iPhone
                if any(nombre_lower.endswith(ext) for ext in
                       ['.jpg', '.jpeg', '.png', '.heic']) and not '__macosx' in nombre_lower:
                    try:
                        img_data = z_in.read(nombre)
                        img = Image.open(BytesIO(img_data)).convert("RGBA")

                        # Re-encuadre 12x8 cm (709x472 px)
                        img_final = ImageOps.fit(img, (709, 472), Image.Resampling.LANCZOS)
                        img_w, img_h = img_final.size

                        # --- LOGO (Esquina superior derecha, margen 5) ---
                        factor = 0.20
                        nw = int(img_w * factor)
                        ratio = nw / float(logo_org.size[0])
                        logo_ready = logo_org.resize((nw, int(logo_org.size[1] * ratio)), Image.Resampling.LANCZOS)

                        # Pegamos usando el propio logo como máscara de transparencia
                        img_final.paste(logo_ready, (img_w - logo_ready.size[0] - 5, 5), logo_ready)

                        # --- MARCA DE AGUA TEXTO (Centro abajo, margen 5) ---
                        txt_layer = Image.new('RGBA', img_final.size, (255, 255, 255, 0))
                        draw = ImageDraw.Draw(txt_layer)

                        # Intentamos cargar una fuente, si no, la de por defecto
                        try:
                            font = ImageFont.load_default(size=30)
                        except:
                            font = ImageFont.load_default()

                        texto = "rentalholidays.es"
                        # Calculamos tamaño para centrar
                        bbox_txt = draw.textbbox((0, 0), texto, font=font)
                        tw = bbox_txt[2] - bbox_txt[0]
                        th = bbox_txt[3] - bbox_txt[1]

                        # Color gris oscuro con transparencia (alfa=80)
                        draw.text(((img_w - tw) // 2, img_h - th - 5), texto, fill=(50, 50, 50, 80), font=font)

                        # Combinamos capas
                        img_final = Image.alpha_composite(img_final, txt_layer)

                        # Guardar como JPEG para que pesen poco y sean compatibles
                        buf = BytesIO()
                        img_final.convert("RGB").save(buf, format="JPEG", quality=90)

                        nombre_final = os.path.splitext(os.path.basename(nombre))[0] + ".jpg"
                        z_out.writestr(f"editada_{nombre_final}", buf.getvalue())
                        fotos_procesadas += 1
                    except Exception as e:
                        print(f"Error en {nombre}: {e}")
                        continue

    if fotos_procesadas == 0:
        return "No se encontraron fotos procesables en el ZIP", 400

    memory_zip.seek(0)
    return send_file(memory_zip, mimetype='application/zip', as_attachment=True, download_name="fotos_listas.zip")

if __name__ == '__main__':
    # Forzamos el puerto 5000 para evitar el error 404 de tu captura
    app.run(debug=True, port=5000)