from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_mysqldb import MySQL
from fpdf import FPDF
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
import os
import datetime
import json
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = 'clave_secreta_familiar'

# Configuración para desarrollo en Mac (SQLite)
app.config['SQLITE_DB'] = 'planillas.db'

# Configuración de correo (usa Mailtrap para pruebas)
app.config['MAIL_SERVER'] = 'smtp.mailtrap.io'
app.config['MAIL_PORT'] = 2525
app.config['MAIL_USERNAME'] = 'tu_usuario_mailtrap'
app.config['MAIL_PASSWORD'] = 'tu_contraseña_mailtrap'
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USE_SSL'] = False

# Base de datos simple para desarrollo
def get_db():
    import sqlite3
    conn = sqlite3.connect(app.config['SQLITE_DB'])
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with app.app_context():
        db = get_db()
        db.execute('''
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS empleados (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                apellido TEXT NOT NULL,
                cedula TEXT UNIQUE NOT NULL,
                puesto TEXT NOT NULL,
                salario_base REAL NOT NULL,
                email TEXT NOT NULL
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS planillas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                empleado_id INTEGER NOT NULL,
                mes TEXT NOT NULL,
                año TEXT NOT NULL,
                salario_base REAL NOT NULL,
                horas_extras REAL NOT NULL,
                bonos REAL NOT NULL,
                deducciones REAL NOT NULL,
                seguro_social REAL NOT NULL,
                impuesto_renta REAL NOT NULL,
                salario_neto REAL NOT NULL,
                fecha_creacion TEXT NOT NULL,
                FOREIGN KEY (empleado_id) REFERENCES empleados (id)
            )
        ''')
        
        # Insertar usuario admin si no existe
        if not db.execute('SELECT * FROM usuarios WHERE email = ?', ('admin@familia.com',)).fetchone():
            db.execute(
                'INSERT INTO usuarios (nombre, email, password) VALUES (?, ?, ?)',
                ('Administrador', 'admin@familia.com', generate_password_hash('admin123')))
        
        db.commit()

@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        
        db = get_db()
        user = db.execute('SELECT * FROM usuarios WHERE email = ?', (email,)).fetchone()
        
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['user_name'] = user['nombre']
            return redirect(url_for('dashboard'))
        else:
            flash('Credenciales incorrectas', 'danger')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    db = get_db()
    
    # Estadísticas básicas
    total_empleados = db.execute('SELECT COUNT(*) FROM empleados').fetchone()[0]
    total_planillas = db.execute('SELECT COUNT(*) FROM planillas').fetchone()[0]
    
    return render_template('dashboard.html', 
                         nombre=session['user_name'],
                         total_empleados=total_empleados,
                         total_planillas=total_planillas)

@app.route('/empleados', methods=['GET', 'POST'])
def empleados():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    db = get_db()
    
    if request.method == 'POST':
        try:
            nombre = request.form['nombre']
            apellido = request.form['apellido']
            cedula = request.form['cedula']
            puesto = request.form['puesto']
            salario_base = float(request.form['salario_base'])
            email = request.form['email']
            
            db.execute('''
                INSERT INTO empleados 
                (nombre, apellido, cedula, puesto, salario_base, email)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (nombre, apellido, cedula, puesto, salario_base, email))
            db.commit()
            flash('Empleado agregado correctamente', 'success')
        except Exception as e:
            db.rollback()
            flash(f'Error al agregar empleado: {str(e)}', 'danger')
    
    empleados = db.execute('SELECT * FROM empleados ORDER BY nombre').fetchall()
    return render_template('empleados.html', empleados=empleados)

@app.route('/planillas', methods=['GET', 'POST'])
def planillas():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    db = get_db()
    
    if request.method == 'POST':
        try:
            empleado_id = request.form['empleado_id']
            mes = request.form['mes']
            año = request.form['año']
            horas_extras = float(request.form.get('horas_extras', 0))
            bonos = float(request.form.get('bonos', 0))
            deducciones = float(request.form.get('deducciones', 0))
            
            # Obtener datos del empleado
            empleado = db.execute('SELECT * FROM empleados WHERE id = ?', (empleado_id,)).fetchone()
            
            if not empleado:
                flash('Empleado no encontrado', 'danger')
                return redirect(url_for('planillas'))
            
            # Cálculos de planilla
            salario_base = empleado['salario_base']
            valor_hora_extra = salario_base / 240 * 1.5  # 1.5 es recargo por hora extra
            salario_bruto = salario_base + (horas_extras * valor_hora_extra) + bonos
            seguro_social = salario_bruto * 0.0975  # Aprox 9.75% para seguro social
            impuesto_renta = calcular_impuesto_renta(salario_bruto)
            salario_neto = salario_bruto - seguro_social - impuesto_renta - deducciones
            
            # Insertar planilla
            db.execute('''
                INSERT INTO planillas (
                    empleado_id, mes, año, salario_base, horas_extras,
                    bonos, deducciones, seguro_social, impuesto_renta, salario_neto, fecha_creacion
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                empleado_id, mes, año, salario_base, horas_extras,
                bonos, deducciones, seguro_social, impuesto_renta, salario_neto,
                datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ))
            db.commit()
            
            # Generar y enviar planilla
            pdf_path = generar_pdf_planilla(empleado, {
                'mes': mes,
                'año': año,
                'salario_base': salario_base,
                'horas_extras': horas_extras,
                'valor_hora_extra': valor_hora_extra,
                'bonos': bonos,
                'deducciones': deducciones,
                'seguro_social': seguro_social,
                'impuesto_renta': impuesto_renta,
                'salario_neto': salario_neto
            })
            
            if enviar_planilla_por_correo(empleado['email'], pdf_path, empleado['nombre'], f"{mes} {año}"):
                flash('Planilla generada y enviada correctamente', 'success')
            else:
                flash('Planilla generada pero hubo un error al enviar el correo', 'warning')
            
        except Exception as e:
            db.rollback()
            flash(f'Error al generar planilla: {str(e)}', 'danger')
    
    empleados = db.execute('SELECT id, nombre, apellido FROM empleados ORDER BY nombre').fetchall()
    planillas = db.execute('''
        SELECT p.*, e.nombre, e.apellido 
        FROM planillas p
        JOIN empleados e ON p.empleado_id = e.id
        ORDER BY p.año DESC, p.mes DESC
    ''').fetchall()
    
    return render_template('planillas.html', empleados=empleados, planillas=planillas)

def calcular_impuesto_renta(salario_bruto):
    # Ejemplo simplificado - ajusta según las leyes de tu país
    if salario_bruto <= 1000:
        return 0
    elif salario_bruto <= 2000:
        return salario_bruto * 0.10
    else:
        return salario_bruto * 0.20

def generar_pdf_planilla(empleado, datos):
    pdf = FPDF()
    pdf.add_page()
    
    # Encabezado
    pdf.set_font('Arial', 'B', 16)
    pdf.cell(0, 10, 'COLILLA DE PAGO', 0, 1, 'C')
    pdf.ln(5)
    
    # Información empleado
    pdf.set_font('Arial', '', 12)
    pdf.cell(0, 10, f"Empleado: {empleado['nombre']} {empleado['apellido']}", 0, 1)
    pdf.cell(0, 10, f"Cédula: {empleado['cedula']}", 0, 1)
    pdf.cell(0, 10, f"Periodo: {datos['mes']} {datos['año']}", 0, 1)
    pdf.ln(10)
    
    # Tabla de ingresos
    pdf.set_font('Arial', 'B', 12)
    pdf.cell(0, 10, 'INGRESOS', 0, 1)
    pdf.set_font('Arial', '', 10)
    
    pdf.cell(100, 8, 'Salario base', 1)
    pdf.cell(0, 8, f"${datos['salario_base']:,.2f}", 1, 1, 'R')
    
    if datos['horas_extras'] > 0:
        pdf.cell(100, 8, f"Horas extras ({datos['horas_extras']} hrs)", 1)
        pdf.cell(0, 8, f"${datos['horas_extras'] * datos['valor_hora_extra']:,.2f}", 1, 1, 'R')
    
    if datos['bonos'] > 0:
        pdf.cell(100, 8, 'Bonos', 1)
        pdf.cell(0, 8, f"${datos['bonos']:,.2f}", 1, 1, 'R')
    
    pdf.cell(100, 8, 'Total ingresos', 1)
    total_ingresos = datos['salario_base'] + (datos['horas_extras'] * datos['valor_hora_extra']) + datos['bonos']
    pdf.cell(0, 8, f"${total_ingresos:,.2f}", 1, 1, 'R')
    pdf.ln(5)
    
    # Tabla de deducciones
    pdf.set_font('Arial', 'B', 12)
    pdf.cell(0, 10, 'DEDUCCIONES', 0, 1)
    pdf.set_font('Arial', '', 10)
    
    pdf.cell(100, 8, 'Seguro social (9.75%)', 1)
    pdf.cell(0, 8, f"${datos['seguro_social']:,.2f}", 1, 1, 'R')
    
    if datos['impuesto_renta'] > 0:
        pdf.cell(100, 8, 'Impuesto sobre la renta', 1)
        pdf.cell(0, 8, f"${datos['impuesto_renta']:,.2f}", 1, 1, 'R')
    
    if datos['deducciones'] > 0:
        pdf.cell(100, 8, 'Otras deducciones', 1)
        pdf.cell(0, 8, f"${datos['deducciones']:,.2f}", 1, 1, 'R')
    
    pdf.cell(100, 8, 'Total deducciones', 1)
    total_deducciones = datos['seguro_social'] + datos['impuesto_renta'] + datos['deducciones']
    pdf.cell(0, 8, f"${total_deducciones:,.2f}", 1, 1, 'R')
    pdf.ln(10)
    
    # Total neto
    pdf.set_font('Arial', 'B', 14)
    pdf.cell(100, 10, 'SALARIO NETO', 1)
    pdf.cell(0, 10, f"${datos['salario_neto']:,.2f}", 1, 1, 'R')
    
    # Guardar archivo
    if not os.path.exists('tmp'):
        os.makedirs('tmp')
    
    pdf_path = f"tmp/planilla_{empleado['id']}_{datos['mes']}_{datos['año']}.pdf"
    pdf.output(pdf_path)
    
    return pdf_path

def enviar_planilla_por_correo(destinatario, pdf_path, nombre_empleado, periodo):
    try:
        # Configurar mensaje
        msg = MIMEMultipart()
        msg['From'] = app.config['MAIL_USERNAME']
        msg['To'] = destinatario
        msg['Subject'] = f"Colilla de pago - {periodo}"
        
        # Cuerpo del mensaje
        cuerpo = f"""
        <html>
        <body>
            <p>Estimado/a {nombre_empleado},</p>
            <p>Adjunto encontrará su colilla de pago correspondiente al periodo {periodo}.</p>
            <p>Saludos cordiales,</p>
            <p>Departamento de Recursos Humanos</p>
        </body>
        </html>
        """
        msg.attach(MIMEText(cuerpo, 'html'))
        
        # Adjuntar PDF
        with open(pdf_path, 'rb') as f:
            adjunto = MIMEApplication(f.read(), _subtype='pdf')
            adjunto.add_header('Content-Disposition', 'attachment', 
                             filename=f"Colilla_{periodo.replace(' ', '_')}.pdf")
            msg.attach(adjunto)
        
        # Enviar correo
        with smtplib.SMTP(app.config['MAIL_SERVER'], app.config['MAIL_PORT']) as server:
            server.starttls()
            server.login(app.config['MAIL_USERNAME'], app.config['MAIL_PASSWORD'])
            server.send_message(msg)
        
        return True
    except Exception as e:
        print(f"Error enviando correo: {str(e)}")
        return False

if __name__ == '__main__':
    init_db()
    app.run(debug=True)