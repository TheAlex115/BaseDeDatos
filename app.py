from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, make_response
from functools import wraps
import mariadb
import hashlib
from datetime import datetime
from io import BytesIO
try:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    from reportlab.lib.units import inch
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False

app = Flask(__name__)
app.secret_key = "tu_clave_super_secreta_cambiar_en_produccion_12345"
app.config['TEMPLATES_AUTO_RELOAD'] = True

# Constante de IVA
IVA_PORCENTAJE = 0.16

# =======================
# CONEXIÓN A BASE DE DATOS
# =======================
def conectar_bd():
    try:
        conn = mariadb.connect(
            host="localhost",
            user="alex",
            password="12345",
            database="MSI",
            port=3306
        )
        return conn
    except mariadb.Error as e:
        print(f"Error conectando a la base de datos: {e}")
        return None
# =======================
# FUNCIÓN PARA HASHEAR CONTRASEÑAS
# =======================
def hash_password(password):
    """Hashea la contraseña usando SHA256"""
    return hashlib.sha256(password.encode()).hexdigest()

# =======================
# FUNCIONES DE CÁLCULO DE IVA
# =======================
def calcular_subtotal(monto):
    """Calcula el subtotal (monto sin IVA)"""
    return round(monto, 2)

def calcular_iva(subtotal):
    """Calcula el IVA del 16%"""
    return round(subtotal * IVA_PORCENTAJE, 2)

def calcular_total_con_iva(subtotal):
    """Calcula el total incluyendo IVA"""
    return round(subtotal + calcular_iva(subtotal), 2)

# =======================
# DECORADORES DE PERMISOS
# =======================
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'usuario' not in session:
            flash("Por favor inicia sesión primero", "error")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_empleado_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'rol' not in session or session['rol'] not in ['Administrador', 'Empleado']:
            flash("No tienes permisos para acceder a esta sección", "error")
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'rol' not in session or session['rol'] != 'Administrador':
            flash("Solo administradores pueden acceder", "error")
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# =======================
# RUTA DE LOGIN
# =======================
@app.route("/", methods=["GET", "POST"])
def login():
    if 'usuario' in session:
        return redirect(url_for('dashboard'))
    
    if request.method == "POST":
        usuario = request.form.get("usuario", "").strip()
        clave = request.form.get("contraseña", "").strip()
        
        if not usuario or not clave:
            return render_template("login.html", error="Usuario y contraseña son requeridos")
        
        clave_hasheada = hash_password(clave)
        
        conn = conectar_bd()
        if conn:
            try:
                cur = conn.cursor()
                cur.execute("""
                    SELECT u.ID, u.nombre, u.nombre_usuario, r.nombre_rol 
                    FROM usuario u 
                    LEFT JOIN roles r ON u.ID_rol = r.ID_rol 
                    WHERE u.nombre_usuario = %s AND u.clave = %s AND u.activo = 1
                """, (usuario, clave_hasheada))
                resultado = cur.fetchone()
                
                if resultado:
                    cur.execute("UPDATE usuario SET ultima_sesion = NOW() WHERE ID = %s", (resultado[0],))
                    conn.commit()
                    
                    session["usuario"] = resultado[2]
                    session["user_id"] = resultado[0]
                    session["nombre_completo"] = resultado[1]
                    session["rol"] = resultado[3] or "Cliente"
                    
                    flash(f"¡Bienvenido {resultado[1]}!", "success")
                    return redirect(url_for("dashboard"))
                else:
                    return render_template("login.html", error="Usuario o contraseña incorrectos")
            except mariadb.Error as e:
                return render_template("login.html", error=f"Error en la base de datos: {e}")
            finally:
                conn.close()
        else:
            return render_template("login.html", error="Error de conexión a la base de datos")
    
    return render_template("login.html")

# =======================
# DASHBOARD
# =======================
@app.route("/dashboard")
@login_required
def dashboard():
    rol = session.get('rol', 'Cliente')
    
    if rol == 'Cliente':
        return redirect(url_for('catalogo_cliente'))
    
    conn = conectar_bd()
    stats = {
        'total_productos': 0,
        'ventas_hoy': 0,
        'ingresos_hoy': 0,
        'productos_bajo_stock': 0,
        'ultimas_ventas': []
    }
    
    if conn:
        try:
            cur = conn.cursor()
            
            cur.execute("SELECT COUNT(*) FROM componentes WHERE activo = 1")
            stats['total_productos'] = cur.fetchone()[0] or 0
            
            cur.execute("SELECT COUNT(*) FROM ventas WHERE fecha_venta = CURDATE()")
            stats['ventas_hoy'] = cur.fetchone()[0] or 0
            
            cur.execute("SELECT COALESCE(SUM(total), 0) FROM ventas WHERE fecha_venta = CURDATE()")
            stats['ingresos_hoy'] = cur.fetchone()[0] or 0
            
            cur.execute("SELECT COUNT(*) FROM componentes WHERE stock <= stock_minimo AND activo = 1")
            stats['productos_bajo_stock'] = cur.fetchone()[0] or 0
            
            cur.execute("""
                SELECT v.ID_venta, c.nombre, v.fecha_venta, v.total 
                FROM ventas v 
                LEFT JOIN cliente c ON v.ID_cliente = c.ID 
                ORDER BY v.fecha_venta DESC, v.ID_venta DESC LIMIT 5
            """)
            stats['ultimas_ventas'] = cur.fetchall()
            
        except Exception as e:
            flash(f"Error al cargar datos: {e}", "error")
        finally:
            conn.close()
    
    return render_template("dashboard.html", 
                          usuario=session["usuario"], 
                          rol=rol, 
                          **stats)

# =======================
# CATÁLOGO PARA CLIENTES
# =======================
@app.route("/catalogo")
@login_required
def catalogo_cliente():
    conn = conectar_bd()
    productos_lista = []
    carrito = session.get('carrito', [])
    
    if conn:
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT ID_componente, nombre, marca, precio_venta, stock, imagen_url
                FROM componentes 
                WHERE stock > 0 AND activo = 1
                ORDER BY nombre
            """)
            productos_lista = cur.fetchall()
            
            # COMENTAR O ELIMINAR ESTAS LÍNEAS DE DEBUG:
            # print("PRODUCTOS CARGADOS:")
            # for p in productos_lista:
            #     print(f"ID: {p[0]}, Nombre: {p[1]}, Imagen: {p[5]}")
                
        except Exception as e:
            flash(f"Error al cargar productos: {e}", "error")
            # print(f"ERROR: {e}")  # También comentar este
        finally:
            conn.close()
    
    return render_template("catalogo_clientes.html", 
                          productos=productos_lista, 
                          carrito=carrito,
                          usuario=session["usuario"],
                          rol=session.get('rol'))

# =======================
# CARRITO DE COMPRAS
# =======================
@app.route("/agregar_carrito/<int:producto_id>", methods=["POST"])
@login_required
def agregar_carrito(producto_id):
    cantidad = int(request.form.get('cantidad', 1))
    
    if cantidad <= 0:
        flash("Cantidad inválida", "error")
        return redirect(url_for('catalogo_cliente'))
    
    if 'carrito' not in session:
        session['carrito'] = []
    
    conn = conectar_bd()
    if conn:
        try:
            cur = conn.cursor()
            cur.execute("SELECT nombre, precio_venta, stock FROM componentes WHERE ID_componente = %s AND activo = 1", (producto_id,))
            producto = cur.fetchone()
            
            if producto and producto[2] >= cantidad:
                carrito = session['carrito']
                encontrado = False
                for item in carrito:
                    if item['id'] == producto_id:
                        nueva_cantidad = item['cantidad'] + cantidad
                        if nueva_cantidad <= producto[2]:
                            item['cantidad'] = nueva_cantidad
                            encontrado = True
                        else:
                            flash(f"Stock insuficiente. Disponible: {producto[2]}", "error")
                            return redirect(url_for('catalogo_cliente'))
                        break
                
                if not encontrado:
                    carrito.append({
                        'id': producto_id,
                        'nombre': producto[0],
                        'precio': float(producto[1]),
                        'cantidad': cantidad
                    })
                
                session['carrito'] = carrito
                session.modified = True
                flash(f"Producto agregado al carrito", "success")
            else:
                flash("Stock insuficiente o producto no disponible", "error")
        except Exception as e:
            flash(f"Error: {e}", "error")
        finally:
            conn.close()
    
    return redirect(url_for('catalogo_cliente'))

@app.route("/ver_carrito")
@login_required
def ver_carrito():
    carrito = session.get('carrito', [])
    subtotal = sum(item['precio'] * item['cantidad'] for item in carrito)
    iva = calcular_iva(subtotal)
    total = calcular_total_con_iva(subtotal)
    
    return render_template("carrito.html", 
                          carrito=carrito, 
                          subtotal=subtotal,
                          iva=iva,
                          total=total, 
                          usuario=session["usuario"])

@app.route("/vaciar_carrito")
@login_required
def vaciar_carrito():
    session['carrito'] = []
    session.modified = True
    flash("Carrito vaciado", "info")
    return redirect(url_for('ver_carrito'))

@app.route("/procesar_pago", methods=["POST"])
@login_required
def procesar_pago():
    carrito = session.get('carrito', [])
    
    if not carrito:
        flash("El carrito está vacío", "error")
        return redirect(url_for('catalogo_cliente'))
    
    conn = conectar_bd()
    if not conn:
        flash("Error de conexión", "error")
        return redirect(url_for('ver_carrito'))
    
    try:
        cur = conn.cursor()
        subtotal = sum(item['precio'] * item['cantidad'] for item in carrito)
        total = calcular_total_con_iva(subtotal)
        
        # Verificar stock antes de procesar
        for item in carrito:
            cur.execute("SELECT stock FROM componentes WHERE ID_componente = %s", (item['id'],))
            result = cur.fetchone()
            if not result or result[0] < item['cantidad']:
                flash(f"Stock insuficiente para {item['nombre']}", "error")
                return redirect(url_for('ver_carrito'))
        
        # Crear venta con el total que incluye IVA
        cur.execute("""
            INSERT INTO ventas (ID_cliente, fecha_venta, total, metodo_pago, estado) 
            VALUES (%s, CURDATE(), %s, 'Efectivo', 'Completada')
        """, (session['user_id'], total))
        venta_id = cur.lastrowid
        
        # Insertar detalles y actualizar stock
        for item in carrito:
            cur.execute("""
                INSERT INTO detalle_venta (ID_venta, ID_producto, cantidad, precio_venta, subtotal) 
                VALUES (%s, %s, %s, %s, %s)
            """, (venta_id, item['id'], item['cantidad'], item['precio'], item['precio'] * item['cantidad']))
            
            cur.execute("UPDATE componentes SET stock = stock - %s WHERE ID_componente = %s", 
                       (item['cantidad'], item['id']))
        
        conn.commit()
        
        session['carrito'] = []
        session.modified = True
        
        flash(f"¡Compra realizada exitosamente! Total: ${total:.2f} (incluye IVA)", "success")
        return redirect(url_for('catalogo_cliente'))
        
    except Exception as e:
        if conn:
            conn.rollback()
        flash(f"Error al procesar pago: {e}", "error")
        return redirect(url_for('ver_carrito'))
    finally:
        if conn:
            conn.close()

# =======================
# PRODUCTOS (Admin/Empleado)
# =======================
@app.route("/productos")
@login_required
@admin_empleado_required
def productos():
    conn = conectar_bd()
    productos_lista = []
    if conn:
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT 
                    c.ID_componente, 
                    c.nombre, 
                    c.marca, 
                    c.precio_compra,
                    c.precio_venta,
                    c.stock,
                    p.nombre as proveedor,
                    (c.precio_venta - c.precio_compra) as utilidad
                FROM componentes c
                LEFT JOIN proveedor p ON c.ID_proveedor = p.ID_proveedor
                WHERE c.activo = 1
                ORDER BY c.nombre
            """)
            productos_lista = cur.fetchall()
        except Exception as e:
            flash(f"Error: {e}", "error")
        finally:
            conn.close()
    
    return render_template("productos.html", productos=productos_lista)

@app.route("/editar_producto/<int:producto_id>", methods=["GET", "POST"])
@login_required
@admin_empleado_required
def editar_producto(producto_id):
    conn = conectar_bd()
    if not conn:
        flash("Error de conexión", "error")
        return redirect(url_for('productos'))
    
    try:
        cur = conn.cursor()
        
        if request.method == "POST":
            nombre = request.form.get("nombre", "").strip()
            marca = request.form.get("marca", "").strip()
            precio_compra = request.form.get("precio_compra", "").strip()
            precio_venta = request.form.get("precio_venta", "").strip()
            stock = request.form.get("stock", "").strip()
            categoria_id = request.form.get("categoria_id", "").strip()
            proveedor_id = request.form.get("proveedor_id", "").strip()
            
            if not all([nombre, marca, precio_compra, precio_venta, stock]):
                flash("Todos los campos son requeridos", "error")
            else:
                try:
                    precio_compra = float(precio_compra)
                    precio_venta = float(precio_venta)
                    stock = int(stock)
                    
                    if precio_compra < 0 or precio_venta < 0 or stock < 0:
                        flash("Los valores deben ser positivos", "error")
                    elif precio_venta < precio_compra:
                        flash("El precio de venta no puede ser menor al de compra", "error")
                    else:
                        cur.execute("""
                            UPDATE componentes 
                            SET nombre = %s, marca = %s, precio_compra = %s, 
                                precio_venta = %s, stock = %s, ID_categoria = %s, ID_proveedor = %s
                            WHERE ID_componente = %s
                        """, (nombre, marca, precio_compra, precio_venta, stock, categoria_id, proveedor_id, producto_id))
                        conn.commit()
                        flash("Producto actualizado exitosamente", "success")
                        return redirect(url_for('productos'))
                except ValueError:
                    flash("Valores numéricos inválidos", "error")
        
        cur.execute("""
            SELECT ID_componente, nombre, marca, ID_categoria, ID_proveedor, 
                   precio_compra, precio_venta, stock
            FROM componentes WHERE ID_componente = %s
        """, (producto_id,))
        producto = cur.fetchone()
        
        if not producto:
            flash("Producto no encontrado", "error")
            return redirect(url_for('productos'))
        
        cur.execute("SELECT ID_categoria, nombre FROM categoria WHERE activo = 1 ORDER BY nombre")
        categorias = cur.fetchall()
        
        cur.execute("SELECT ID_proveedor, nombre FROM proveedor WHERE activo = 1 ORDER BY nombre")
        proveedores = cur.fetchall()
        
        return render_template("editar_prodcutos.html", 
                             producto=producto, 
                             categorias=categorias, 
                             proveedores=proveedores)
        
    except Exception as e:
        flash(f"Error: {e}", "error")
        return redirect(url_for('productos'))
    finally:
        if conn:
            conn.close()

@app.route("/agregar_producto", methods=["GET", "POST"])
@login_required
@admin_empleado_required
def agregar_producto():
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        marca = request.form.get("marca", "").strip()
        precio = request.form.get("precio", "").strip()
        stock = request.form.get("stock", "").strip()
        
        if not all([nombre, marca, precio, stock]):
            flash("Todos los campos son requeridos", "error")
            return render_template("agregar_producto.html")
        
        try:
            precio = float(precio)
            stock = int(stock)
            
            if precio < 0 or stock < 0:
                flash("El precio y stock deben ser positivos", "error")
                return render_template("agregar_producto.html")
            
            conn = conectar_bd()
            if conn:
                cur = conn.cursor()
                cur.execute("""
                    INSERT INTO componentes (nombre, marca, precio_venta, precio_compra, stock, ID_categoria, ID_proveedor) 
                    VALUES (%s, %s, %s, %s, %s, 1, 1)
                """, (nombre, marca, precio, precio * 0.8, stock))
                conn.commit()
                flash("Producto agregado exitosamente", "success")
                return redirect(url_for('productos'))
        except ValueError:
            flash("Precio o stock inválidos", "error")
        except Exception as e:
            flash(f"Error: {e}", "error")
        finally:
            if conn:
                conn.close()
    
    return render_template("agregar_producto.html")

@app.route("/actualizar_stock/<int:producto_id>", methods=["POST"])
@login_required
@admin_empleado_required
def actualizar_stock(producto_id):
    data = request.get_json()
    nuevo_stock = data.get('stock')
    
    if nuevo_stock is None or nuevo_stock < 0:
        return jsonify({'success': False, 'message': 'Stock inválido'})
    
    conn = conectar_bd()
    if conn:
        try:
            cur = conn.cursor()
            cur.execute("UPDATE componentes SET stock = %s WHERE ID_componente = %s", (nuevo_stock, producto_id))
            conn.commit()
            return jsonify({'success': True})
        except Exception as e:
            return jsonify({'success': False, 'message': str(e)})
        finally:
            conn.close()
    
    return jsonify({'success': False, 'message': 'Error de conexión'})

# =======================
# API: Obtener precio de compra de producto
# =======================
@app.route("/api/producto/<int:producto_id>/precio_compra")
@login_required
@admin_empleado_required
def api_precio_compra(producto_id):
    conn = conectar_bd()
    if not conn:
        return jsonify({'error': 'Error de conexión'}), 500
    
    try:
        cur = conn.cursor()
        cur.execute("SELECT precio_compra FROM componentes WHERE ID_componente = %s", (producto_id,))
        result = cur.fetchone()
        
        if result:
            return jsonify({'precio_compra': float(result[0])})
        else:
            return jsonify({'error': 'Producto no encontrado'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

# =======================
# PROVEEDORES (Admin/Empleado)
# =======================
@app.route("/proveedores")
@login_required
@admin_empleado_required
def proveedores():
    conn = conectar_bd()
    proveedores_lista = []
    if conn:
        try:
            cur = conn.cursor()
            cur.execute("SELECT ID_proveedor, nombre, contacto, correo, telefono FROM proveedor WHERE activo = 1 ORDER BY nombre")
            proveedores_lista = cur.fetchall()
        except Exception as e:
            flash(f"Error: {e}", "error")
        finally:
            conn.close()
    
    return render_template("proveedores.html", proveedores=proveedores_lista)

@app.route("/agregar_proveedor", methods=["GET", "POST"])
@login_required
@admin_empleado_required
def agregar_proveedor():
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        contacto = request.form.get("contacto", "").strip()
        correo = request.form.get("correo", "").strip()
        telefono = request.form.get("telefono", "").strip()
        
        if not nombre:
            flash("El nombre del proveedor es requerido", "error")
            return render_template("agregar_proveedor.html")
        
        conn = conectar_bd()
        if conn:
            try:
                cur = conn.cursor()
                cur.execute("""
                    INSERT INTO proveedor (nombre, contacto, correo, telefono, activo) 
                    VALUES (%s, %s, %s, %s, 1)
                """, (nombre, contacto or None, correo or None, telefono or None))
                conn.commit()
                flash("Proveedor agregado exitosamente", "success")
                return redirect(url_for('proveedores'))
            except Exception as e:
                flash(f"Error: {e}", "error")
            finally:
                conn.close()
    
    return render_template("agregar_proveedor.html")

# =======================
# VENTAS (Admin/Empleado)
# =======================
@app.route("/ventas")
@login_required
@admin_empleado_required
def ventas():
    conn = conectar_bd()
    ventas_lista = []
    if conn:
        try:
            cur = conn.cursor()
            # Agregamos fecha_registro para obtener la hora
            cur.execute("""
                SELECT v.ID_venta, c.nombre, v.fecha_venta, v.total,
                       TIME_FORMAT(v.fecha_registro, '%H:%i:%s') as hora
                FROM ventas v 
                LEFT JOIN cliente c ON v.ID_cliente = c.ID 
                ORDER BY v.fecha_venta DESC, v.fecha_registro DESC
            """)
            ventas_lista = cur.fetchall()
        except Exception as e:
            flash(f"Error: {e}", "error")
        finally:
            conn.close()
    
    return render_template("ventas.html", ventas=ventas_lista)

@app.route("/nueva_venta", methods=["GET", "POST"])
@login_required
@admin_empleado_required
def nueva_venta():
    productos = []
    clientes = []
    
    conn = conectar_bd()
    if not conn:
        flash("Error de conexión a la base de datos", "error")
        return render_template("nueva_venta.html", productos=productos, clientes=clientes)
    
    try:
        cur = conn.cursor()
        
        cur.execute("SELECT ID_componente, nombre, precio_venta, stock FROM componentes WHERE stock > 0 AND activo = 1 ORDER BY nombre")
        productos = cur.fetchall()
        
        cur.execute("SELECT ID, nombre FROM cliente WHERE activo = 1 ORDER BY nombre")
        clientes = cur.fetchall()
        
        if request.method == "POST":
            if request.form.get("action") == "crear_cliente":
                nombre_cliente = request.form.get("nombre_cliente", "").strip()
                correo_cliente = request.form.get("correo_cliente", "").strip()
                telefono_cliente = request.form.get("telefono_cliente", "").strip()
                direccion_cliente = request.form.get("direccion_cliente", "").strip()
                
                if not nombre_cliente:
                    flash("El nombre del cliente es requerido", "error")
                    return render_template("nueva_venta.html", productos=productos, clientes=clientes)
                
                try:
                    cur.execute("""
                        INSERT INTO cliente (nombre, correo, telefono, direccion, activo) 
                        VALUES (%s, %s, %s, %s, 1)
                    """, (nombre_cliente, correo_cliente or None, telefono_cliente or None, direccion_cliente or None))
                    conn.commit()
                    flash(f"Cliente '{nombre_cliente}' creado exitosamente", "success")
                    
                    cur.execute("SELECT ID, nombre FROM cliente WHERE activo = 1 ORDER BY nombre")
                    clientes = cur.fetchall()
                    
                    return render_template("nueva_venta.html", productos=productos, clientes=clientes)
                except Exception as e:
                    flash(f"Error al crear cliente: {e}", "error")
                    return render_template("nueva_venta.html", productos=productos, clientes=clientes)
            
            cliente_id = request.form.get("cliente_id", "").strip()
            
            if not cliente_id:
                flash("Debe seleccionar un cliente", "error")
                return render_template("nueva_venta.html", productos=productos, clientes=clientes)
            
            productos_venta = request.form.getlist("producto[]")
            cantidades = request.form.getlist("cantidad[]")
            precios = request.form.getlist("precio[]")
            
            subtotal = 0
            detalles_venta = []
            
            for i in range(len(productos_venta)):
                if i >= len(cantidades) or i >= len(precios):
                    continue
                    
                producto_id = productos_venta[i]
                if not producto_id:
                    continue
                    
                try:
                    cantidad = int(cantidades[i])
                    precio = float(precios[i])
                except (ValueError, TypeError):
                    continue
                
                if cantidad <= 0 or precio <= 0:
                    continue
                
                cur.execute("SELECT nombre, stock FROM componentes WHERE ID_componente = %s", (producto_id,))
                stock_result = cur.fetchone()
                
                if not stock_result:
                    flash("Producto no encontrado", "error")
                    return render_template("nueva_venta.html", productos=productos, clientes=clientes)
                
                nombre_producto, stock_actual = stock_result
                
                if stock_actual < cantidad:
                    flash(f"Stock insuficiente para {nombre_producto}. Disponible: {stock_actual}", "error")
                    return render_template("nueva_venta.html", productos=productos, clientes=clientes)
                
                subtotal_producto = cantidad * precio
                subtotal += subtotal_producto
                detalles_venta.append((producto_id, cantidad, precio, subtotal_producto))
            
            if subtotal <= 0 or not detalles_venta:
                flash("Debe agregar al menos un producto válido", "error")
                return render_template("nueva_venta.html", productos=productos, clientes=clientes)
            
            # Calcular total con IVA
            total_con_iva = calcular_total_con_iva(subtotal)
            
            # Guardar venta con el total que incluye IVA
            cur.execute("""
                INSERT INTO ventas (ID_cliente, fecha_venta, total, metodo_pago, estado) 
                VALUES (%s, CURDATE(), %s, 'Efectivo', 'Completada')
            """, (cliente_id, total_con_iva))
            venta_id = cur.lastrowid
            
            for producto_id, cantidad, precio, subtotal_producto in detalles_venta:
                cur.execute("""
                    INSERT INTO detalle_venta (ID_venta, ID_producto, cantidad, precio_venta, subtotal) 
                    VALUES (%s, %s, %s, %s, %s)
                """, (venta_id, producto_id, cantidad, precio, subtotal_producto))
                
                cur.execute("UPDATE componentes SET stock = stock - %s WHERE ID_componente = %s", 
                           (cantidad, producto_id))
            
            conn.commit()
            flash(f"✅ Venta registrada exitosamente! ID: {venta_id}, Subtotal: ${subtotal:.2f}, IVA: ${calcular_iva(subtotal):.2f}, Total: ${total_con_iva:.2f}", "success")
            return redirect(url_for("ventas"))
        
        return render_template("nueva_venta.html", productos=productos, clientes=clientes)
        
    except Exception as e:
        if conn:
            conn.rollback()
        flash(f"Error: {e}", "error")
        return render_template("nueva_venta.html", productos=productos, clientes=clientes)
    finally:
        if conn:
            conn.close()

@app.route("/venta/<int:venta_id>")
@login_required
@admin_empleado_required
def detalle_venta(venta_id):
    conn = conectar_bd()
    venta = None
    detalles = []
    
    if conn:
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT v.ID_venta, c.nombre, v.fecha_venta, v.total 
                FROM ventas v 
                LEFT JOIN cliente c ON v.ID_cliente = c.ID 
                WHERE v.ID_venta = %s
            """, (venta_id,))
            venta = cur.fetchone()
            
            cur.execute("""
                SELECT dv.cantidad, co.nombre, dv.precio_venta, dv.subtotal 
                FROM detalle_venta dv 
                JOIN componentes co ON dv.ID_producto = co.ID_componente 
                WHERE dv.ID_venta = %s
            """, (venta_id,))
            detalles = cur.fetchall()
        except Exception as e:
            flash(f"Error: {e}", "error")
        finally:
            conn.close()
    
    # Calcular subtotal e IVA a partir del total guardado
    if venta:
        total_con_iva = float(venta[3])
        subtotal = round(total_con_iva / 1.16, 2)
        iva = round(total_con_iva - subtotal, 2)
    else:
        subtotal = 0
        iva = 0
        total_con_iva = 0
    
    return render_template("detalle_venta.html", 
                          venta=venta, 
                          detalles=detalles,
                          subtotal=subtotal,
                          iva=iva,
                          total_con_iva=total_con_iva)

# =======================
# COMPRAS (Admin/Empleado)
# =======================
@app.route("/compras")
@login_required
@admin_empleado_required
def compras():
    conn = conectar_bd()
    compras_lista = []
    if conn:
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT c.ID_compra, p.nombre, c.fecha_compra, c.total 
                FROM compras c 
                LEFT JOIN proveedor p ON c.ID_proveedor = p.ID_proveedor 
                ORDER BY c.fecha_compra DESC
            """)
            compras_lista = cur.fetchall()
        except Exception as e:
            flash(f"Error: {e}", "error")
        finally:
            conn.close()
    
    return render_template("compras.html", compras=compras_lista)

@app.route("/nueva_compra", methods=["GET", "POST"])
@login_required
@admin_empleado_required
def nueva_compra():
    productos = []
    proveedores = []
    
    conn = conectar_bd()
    if not conn:
        flash("Error de conexión a la base de datos", "error")
        return redirect(url_for("compras"))
    
    try:
        cur = conn.cursor()
        cur.execute("SELECT ID_componente, nombre FROM componentes WHERE activo = 1 ORDER BY nombre")
        productos = cur.fetchall()
        cur.execute("SELECT ID_proveedor, nombre FROM proveedor WHERE activo = 1 ORDER BY nombre")
        proveedores = cur.fetchall()
        
        if request.method == "POST":
            proveedor_id = request.form.get("proveedor_id")
            productos_compra = request.form.getlist("producto[]")
            cantidades = request.form.getlist("cantidad[]")
            precios = request.form.getlist("precio[]")
            
            if not proveedor_id:
                flash("Debe seleccionar un proveedor", "error")
                return render_template("nueva_compra.html", productos=productos, proveedores=proveedores)
            
            subtotal = 0
            detalles_compra = []
            
            for i in range(len(productos_compra)):
                if i >= len(cantidades) or i >= len(precios):
                    continue
                    
                producto_id = productos_compra[i]
                if not producto_id:
                    continue
                    
                try:
                    cantidad = int(cantidades[i])
                    precio = float(precios[i])
                except (ValueError, TypeError):
                    continue
                
                if cantidad <= 0 or precio <= 0:
                    continue
                
                subtotal_producto = cantidad * precio
                subtotal += subtotal_producto
                detalles_compra.append((producto_id, cantidad, precio, subtotal_producto))
            
            if subtotal <= 0 or not detalles_compra:
                flash("Debe agregar al menos un producto válido", "error")
                return render_template("nueva_compra.html", productos=productos, proveedores=proveedores)
            
            # Calcular total con IVA
            total_con_iva = calcular_total_con_iva(subtotal)
            
            # Guardar compra con el total que incluye IVA
            cur.execute("""
                INSERT INTO compras (ID_proveedor, fecha_compra, total, estado) 
                VALUES (%s, CURDATE(), %s, 'Completada')
            """, (proveedor_id, total_con_iva))
            compra_id = cur.lastrowid
            
            for producto_id, cantidad, precio, subtotal_producto in detalles_compra:
                cur.execute("""
                    INSERT INTO detalle_compra (ID_compra, ID_producto, cantidad, precio_compra, subtotal) 
                    VALUES (%s, %s, %s, %s, %s)
                """, (compra_id, producto_id, cantidad, precio, subtotal_producto))
                
                # Actualizar precio_compra y stock del producto
                cur.execute("""
                    UPDATE componentes 
                    SET stock = stock + %s, precio_compra = %s 
                    WHERE ID_componente = %s
                """, (cantidad, precio, producto_id))
            
            conn.commit()
            flash(f"Compra registrada exitosamente! ID: {compra_id}, Subtotal: ${subtotal:.2f}, IVA: ${calcular_iva(subtotal):.2f}, Total: ${total_con_iva:.2f}", "success")
            return redirect(url_for("compras"))
        
        return render_template("nueva_compra.html", productos=productos, proveedores=proveedores)
        
    except mariadb.Error as e:
        if conn:
            conn.rollback()
        flash(f"Error en la base de datos: {e}", "error")
        return render_template("nueva_compra.html", productos=productos, proveedores=proveedores)
    finally:
        if conn:
            conn.close()

@app.route("/compra/<int:compra_id>")
@login_required
@admin_empleado_required
def detalle_compra(compra_id):
    conn = conectar_bd()
    compra = None
    detalles = []
    
    if conn:
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT c.ID_compra, p.nombre, c.fecha_compra, c.total, c.estado
                FROM compras c 
                LEFT JOIN proveedor p ON c.ID_proveedor = p.ID_proveedor 
                WHERE c.ID_compra = %s
            """, (compra_id,))
            compra = cur.fetchone()
            
            if compra:
                cur.execute("""
                    SELECT dc.cantidad, co.nombre, dc.precio_compra, dc.subtotal 
                    FROM detalle_compra dc 
                    JOIN componentes co ON dc.ID_producto = co.ID_componente 
                    WHERE dc.ID_compra = %s
                """, (compra_id,))
                detalles = cur.fetchall()
        except Exception as e:
            flash(f"Error: {e}", "error")
        finally:
            conn.close()
    
    if not compra:
        flash("Compra no encontrada", "error")
        return redirect(url_for('compras'))
    
    # Calcular subtotal e IVA a partir del total guardado
    total_con_iva = float(compra[3])
    subtotal = round(total_con_iva / 1.16, 2)
    iva = round(total_con_iva - subtotal, 2)
    
    return render_template("detalle_compra.html", 
                          compra=compra, 
                          detalles=detalles,
                          subtotal=subtotal,
                          iva=iva,
                          total_con_iva=total_con_iva)

# =======================
# GENERAR PDF VENTA
# =======================
@app.route("/venta/<int:venta_id>/pdf")
@login_required
@admin_empleado_required
def generar_pdf_venta(venta_id):
    if not REPORTLAB_AVAILABLE:
        flash("ReportLab no está instalado. Ejecute: pip install reportlab", "error")
        return redirect(url_for('detalle_venta', venta_id=venta_id))
    
    conn = conectar_bd()
    if not conn:
        flash("Error de conexión", "error")
        return redirect(url_for('ventas'))
    
    try:
        cur = conn.cursor()
        
        # Obtener datos de la venta
        cur.execute("""
            SELECT v.ID_venta, c.nombre, v.fecha_venta, v.total, v.metodo_pago
            FROM ventas v 
            LEFT JOIN cliente c ON v.ID_cliente = c.ID 
            WHERE v.ID_venta = %s
        """, (venta_id,))
        venta = cur.fetchone()
        
        if not venta:
            flash("Venta no encontrada", "error")
            return redirect(url_for('ventas'))
        
        # Obtener detalles
        cur.execute("""
            SELECT dv.cantidad, co.nombre, dv.precio_venta, dv.subtotal 
            FROM detalle_venta dv 
            JOIN componentes co ON dv.ID_producto = co.ID_componente 
            WHERE dv.ID_venta = %s
        """, (venta_id,))
        detalles = cur.fetchall()
        
        # Calcular subtotal e IVA
        total_con_iva = float(venta[3])
        subtotal = round(total_con_iva / 1.16, 2)
        iva = round(total_con_iva - subtotal, 2)
        
        # Crear PDF
        buffer = BytesIO()
        p = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter
        
        # Encabezado
        p.setFont("Helvetica-Bold", 20)
        p.drawString(1*inch, height - 1*inch, "MSI PC - Recibo de Venta")
        
        p.setFont("Helvetica", 12)
        p.drawString(1*inch, height - 1.5*inch, f"Venta #: {venta[0]}")
        p.drawString(1*inch, height - 1.75*inch, f"Cliente: {venta[1]}")
        p.drawString(1*inch, height - 2*inch, f"Fecha: {venta[2]}")
        p.drawString(1*inch, height - 2.25*inch, f"Metodo de Pago: {venta[4]}")
        
        # Línea separadora
        p.line(1*inch, height - 2.5*inch, width - 1*inch, height - 2.5*inch)
        
        # Encabezados de tabla
        y = height - 3*inch
        p.setFont("Helvetica-Bold", 11)
        p.drawString(1*inch, y, "Cantidad")
        p.drawString(2*inch, y, "Producto")
        p.drawString(4.5*inch, y, "Precio Unit.")
        p.drawString(5.75*inch, y, "Subtotal")
        
        # Detalles
        p.setFont("Helvetica", 10)
        y -= 0.3*inch
        for detalle in detalles:
            p.drawString(1*inch, y, str(detalle[0]))
            p.drawString(2*inch, y, detalle[1][:30])
            p.drawString(4.5*inch, y, f"${detalle[2]:.2f}")
            p.drawString(5.75*inch, y, f"${detalle[3]:.2f}")
            y -= 0.25*inch
            
            if y < 2.5*inch:
                p.showPage()
                y = height - 1*inch
                p.setFont("Helvetica", 10)
        
        # Totales con IVA
        y -= 0.3*inch
        p.line(4*inch, y, width - 1*inch, y)
        y -= 0.25*inch
        
        p.setFont("Helvetica", 11)
        p.drawString(4.5*inch, y, "Subtotal:")
        p.drawString(5.75*inch, y, f"${subtotal:.2f}")
        
        y -= 0.25*inch
        p.drawString(4.5*inch, y, "IVA (16%):")
        p.drawString(5.75*inch, y, f"${iva:.2f}")
        
        y -= 0.3*inch
        p.line(4*inch, y, width - 1*inch, y)
        y -= 0.3*inch
        
        p.setFont("Helvetica-Bold", 14)
        p.drawString(4.5*inch, y, "TOTAL:")
        p.drawString(5.75*inch, y, f"${total_con_iva:.2f}")
        
        # Pie de página
        p.setFont("Helvetica", 9)
        p.drawString(1*inch, 1*inch, "Gracias por su compra - MSI PC")
        p.drawString(1*inch, 0.75*inch, f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        
        p.showPage()
        p.save()
        
        buffer.seek(0)
        response = make_response(buffer.getvalue())
        response.headers['Content-Type'] = 'application/pdf'
        response.headers['Content-Disposition'] = f'inline; filename=venta_{venta_id}.pdf'
        
        return response
        
    except Exception as e:
        flash(f"Error al generar PDF: {e}", "error")
        return redirect(url_for('detalle_venta', venta_id=venta_id))
    finally:
        if conn:
            conn.close()

# =======================
# GENERAR PDF COMPRA
# =======================
@app.route("/compra/<int:compra_id>/pdf")
@login_required
@admin_empleado_required
def generar_pdf_compra(compra_id):
    if not REPORTLAB_AVAILABLE:
        flash("ReportLab no está instalado. Ejecute: pip install reportlab", "error")
        return redirect(url_for('detalle_compra', compra_id=compra_id))
    
    conn = conectar_bd()
    if not conn:
        flash("Error de conexión", "error")
        return redirect(url_for('compras'))
    
    try:
        cur = conn.cursor()
        
        # Obtener datos de la compra
        cur.execute("""
            SELECT c.ID_compra, p.nombre, c.fecha_compra, c.total, c.estado
            FROM compras c 
            LEFT JOIN proveedor p ON c.ID_proveedor = p.ID_proveedor 
            WHERE c.ID_compra = %s
        """, (compra_id,))
        compra = cur.fetchone()
        
        if not compra:
            flash("Compra no encontrada", "error")
            return redirect(url_for('compras'))
        
        # Obtener detalles
        cur.execute("""
            SELECT dc.cantidad, co.nombre, dc.precio_compra, dc.subtotal 
            FROM detalle_compra dc 
            JOIN componentes co ON dc.ID_producto = co.ID_componente 
            WHERE dc.ID_compra = %s
        """, (compra_id,))
        detalles = cur.fetchall()
        
        # Calcular subtotal e IVA
        total_con_iva = float(compra[3])
        subtotal = round(total_con_iva / 1.16, 2)
        iva = round(total_con_iva - subtotal, 2)
        
        # Crear PDF
        buffer = BytesIO()
        p = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter
        
        # Encabezado
        p.setFont("Helvetica-Bold", 20)
        p.drawString(1*inch, height - 1*inch, "MSI PC - Orden de Compra")
        
        p.setFont("Helvetica", 12)
        p.drawString(1*inch, height - 1.5*inch, f"Compra #: {compra[0]}")
        p.drawString(1*inch, height - 1.75*inch, f"Proveedor: {compra[1] or 'N/A'}")
        p.drawString(1*inch, height - 2*inch, f"Fecha: {compra[2]}")
        p.drawString(1*inch, height - 2.25*inch, f"Estado: {compra[4]}")
        
        # Línea separadora
        p.line(1*inch, height - 2.5*inch, width - 1*inch, height - 2.5*inch)
        
        # Encabezados de tabla
        y = height - 3*inch
        p.setFont("Helvetica-Bold", 11)
        p.drawString(1*inch, y, "Cantidad")
        p.drawString(2*inch, y, "Producto")
        p.drawString(4.5*inch, y, "Precio Unit.")
        p.drawString(5.75*inch, y, "Subtotal")
        
        # Detalles
        p.setFont("Helvetica", 10)
        y -= 0.3*inch
        for detalle in detalles:
            p.drawString(1*inch, y, str(detalle[0]))
            p.drawString(2*inch, y, detalle[1][:30])
            p.drawString(4.5*inch, y, f"${detalle[2]:.2f}")
            p.drawString(5.75*inch, y, f"${detalle[3]:.2f}")
            y -= 0.25*inch
            
            if y < 2.5*inch:
                p.showPage()
                y = height - 1*inch
                p.setFont("Helvetica", 10)
        
        # Totales con IVA
        y -= 0.3*inch
        p.line(4*inch, y, width - 1*inch, y)
        y -= 0.25*inch
        
        p.setFont("Helvetica", 11)
        p.drawString(4.5*inch, y, "Subtotal:")
        p.drawString(5.75*inch, y, f"${subtotal:.2f}")
        
        y -= 0.25*inch
        p.drawString(4.5*inch, y, "IVA (16%):")
        p.drawString(5.75*inch, y, f"${iva:.2f}")
        
        y -= 0.3*inch
        p.line(4*inch, y, width - 1*inch, y)
        y -= 0.3*inch
        
        p.setFont("Helvetica-Bold", 14)
        p.drawString(4.5*inch, y, "TOTAL:")
        p.drawString(5.75*inch, y, f"${total_con_iva:.2f}")
        
        # Pie de página
        p.setFont("Helvetica", 9)
        p.drawString(1*inch, 1*inch, "MSI PC - Gestion de Inventario")
        p.drawString(1*inch, 0.75*inch, f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        
        p.showPage()
        p.save()
        
        buffer.seek(0)
        response = make_response(buffer.getvalue())
        response.headers['Content-Type'] = 'application/pdf'
        response.headers['Content-Disposition'] = f'inline; filename=compra_{compra_id}.pdf'
        
        return response
        
    except Exception as e:
        flash(f"Error al generar PDF: {e}", "error")
        return redirect(url_for('detalle_compra', compra_id=compra_id))
    finally:
        if conn:
            conn.close()
            
            
# =======================
# MIS COMPRAS (PARA CLIENTES)
# =======================
@app.route("/mis_compras")
@login_required
def mis_compras():
    """Muestra el historial de compras del cliente"""
    user_id = session.get('user_id')
    
    # Obtener el ID del cliente asociado al usuario
    conn = conectar_bd()
    if not conn:
        flash("Error de conexión", "error")
        return redirect(url_for('catalogo_cliente'))
    
    compras_lista = []
    try:
        cur = conn.cursor()
        
        # Obtener todas las compras (ventas) del cliente
        cur.execute("""
            SELECT v.ID_venta, v.fecha_venta, v.total, v.metodo_pago, 
                   TIME_FORMAT(v.fecha_registro, '%H:%i:%s') as hora
            FROM ventas v
            WHERE v.ID_cliente = %s
            ORDER BY v.fecha_venta DESC, v.fecha_registro DESC
        """, (user_id,))
        compras_lista = cur.fetchall()
        
    except Exception as e:
        flash(f"Error al cargar compras: {e}", "error")
    finally:
        conn.close()
    
    return render_template("mis_compras.html", 
                          compras=compras_lista,
                          usuario=session["usuario"],
                          rol=session.get('rol'))

@app.route("/mis_compras/<int:compra_id>")
@login_required
def detalle_mi_compra(compra_id):
    """Muestra el detalle de una compra específica del cliente"""
    user_id = session.get('user_id')
    
    conn = conectar_bd()
    if not conn:
        flash("Error de conexión", "error")
        return redirect(url_for('mis_compras'))
    
    compra = None
    detalles = []
    
    try:
        cur = conn.cursor()
        
        # Verificar que la compra pertenece al usuario
        cur.execute("""
            SELECT v.ID_venta, v.fecha_venta, v.total, v.metodo_pago,
                   TIME_FORMAT(v.fecha_registro, '%H:%i:%s') as hora
            FROM ventas v
            WHERE v.ID_venta = %s AND v.ID_cliente = %s
        """, (compra_id, user_id))
        compra = cur.fetchone()
        
        if not compra:
            flash("Compra no encontrada o no tienes permiso para verla", "error")
            return redirect(url_for('mis_compras'))
        
        # Obtener los detalles de la compra
        cur.execute("""
            SELECT dv.cantidad, co.nombre, co.marca, dv.precio_venta, dv.subtotal,
                   co.imagen_url
            FROM detalle_venta dv
            JOIN componentes co ON dv.ID_producto = co.ID_componente
            WHERE dv.ID_venta = %s
        """, (compra_id,))
        detalles = cur.fetchall()
        
    except Exception as e:
        flash(f"Error al cargar el detalle: {e}", "error")
        return redirect(url_for('mis_compras'))
    finally:
        conn.close()
    
    # Calcular subtotal e IVA
    total_con_iva = float(compra[2])
    subtotal = round(total_con_iva / 1.16, 2)
    iva = round(total_con_iva - subtotal, 2)
    
    return render_template("detalle_mi_compra.html",
                          compra=compra,
                          detalles=detalles,
                          subtotal=subtotal,
                          iva=iva,
                          total_con_iva=total_con_iva,
                          usuario=session["usuario"],
                          rol=session.get('rol'))

@app.route("/mis_compras/<int:compra_id>/pdf")
@login_required
def descargar_compra_pdf(compra_id):
    """Genera y descarga el PDF de una compra del cliente"""
    if not REPORTLAB_AVAILABLE:
        flash("ReportLab no está instalado. Ejecute: pip install reportlab", "error")
        return redirect(url_for('mis_compras'))
    
    user_id = session.get('user_id')
    
    conn = conectar_bd()
    if not conn:
        flash("Error de conexión", "error")
        return redirect(url_for('mis_compras'))
    
    try:
        cur = conn.cursor()
        
        # Verificar que la compra pertenece al usuario y obtener datos
        cur.execute("""
            SELECT v.ID_venta, c.nombre, v.fecha_venta, v.total, v.metodo_pago,
                   TIME_FORMAT(v.fecha_registro, '%H:%i:%s') as hora
            FROM ventas v
            LEFT JOIN cliente c ON v.ID_cliente = c.ID
            WHERE v.ID_venta = %s AND v.ID_cliente = %s
        """, (compra_id, user_id))
        compra = cur.fetchone()
        
        if not compra:
            flash("Compra no encontrada o no tienes permiso para descargarla", "error")
            return redirect(url_for('mis_compras'))
        
        # Obtener detalles de la compra
        cur.execute("""
            SELECT dv.cantidad, co.nombre, dv.precio_venta, dv.subtotal
            FROM detalle_venta dv
            JOIN componentes co ON dv.ID_producto = co.ID_componente
            WHERE dv.ID_venta = %s
        """, (compra_id,))
        detalles = cur.fetchall()
        
        # Calcular subtotal e IVA
        total_con_iva = float(compra[3])
        subtotal = round(total_con_iva / 1.16, 2)
        iva = round(total_con_iva - subtotal, 2)
        
        # Crear PDF
        buffer = BytesIO()
        p = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter
        
        # Encabezado
        p.setFont("Helvetica-Bold", 24)
        p.drawString(1*inch, height - 1*inch, "MSI PC")
        
        p.setFont("Helvetica-Bold", 16)
        p.drawString(1*inch, height - 1.4*inch, "Comprobante de Compra")
        
        # Información de la compra
        p.setFont("Helvetica", 11)
        p.drawString(1*inch, height - 1.8*inch, f"Compra #: {compra[0]}")
        p.drawString(1*inch, height - 2.05*inch, f"Cliente: {compra[1]}")
        p.drawString(1*inch, height - 2.3*inch, f"Fecha: {compra[2]} - {compra[5]}")
        p.drawString(1*inch, height - 2.55*inch, f"Método de Pago: {compra[4]}")
        
        # Línea separadora
        p.line(1*inch, height - 2.8*inch, width - 1*inch, height - 2.8*inch)
        
        # Encabezados de tabla
        y = height - 3.2*inch
        p.setFont("Helvetica-Bold", 11)
        p.drawString(1*inch, y, "Cant.")
        p.drawString(1.8*inch, y, "Producto")
        p.drawString(4.8*inch, y, "Precio Unit.")
        p.drawString(6*inch, y, "Subtotal")
        
        # Línea debajo de encabezados
        y -= 0.15*inch
        p.line(1*inch, y, width - 1*inch, y)
        
        # Detalles de productos
        p.setFont("Helvetica", 10)
        y -= 0.3*inch
        for detalle in detalles:
            p.drawString(1*inch, y, str(detalle[0]))
            
            # Truncar nombre si es muy largo
            nombre = detalle[1][:35] + "..." if len(detalle[1]) > 35 else detalle[1]
            p.drawString(1.8*inch, y, nombre)
            
            p.drawString(4.8*inch, y, f"${detalle[2]:.2f}")
            p.drawString(6*inch, y, f"${detalle[3]:.2f}")
            y -= 0.25*inch
            
            # Nueva página si es necesario
            if y < 2.5*inch:
                p.showPage()
                y = height - 1*inch
                p.setFont("Helvetica", 10)
        
        # Totales
        y -= 0.3*inch
        p.line(4.5*inch, y, width - 1*inch, y)
        y -= 0.3*inch
        
        p.setFont("Helvetica", 11)
        p.drawString(4.8*inch, y, "Subtotal:")
        p.drawString(6*inch, y, f"${subtotal:.2f}")
        
        y -= 0.25*inch
        p.drawString(4.8*inch, y, "IVA (16%):")
        p.drawString(6*inch, y, f"${iva:.2f}")
        
        y -= 0.35*inch
        p.line(4.5*inch, y, width - 1*inch, y)
        y -= 0.35*inch
        
        p.setFont("Helvetica-Bold", 14)
        p.drawString(4.8*inch, y, "TOTAL:")
        p.drawString(6*inch, y, f"${total_con_iva:.2f}")
        
        # Pie de página
        p.setFont("Helvetica-Oblique", 9)
        p.drawString(1*inch, 1.2*inch, "¡Gracias por tu compra!")
        p.drawString(1*inch, 1*inch, "MSI PC - Tu tienda de confianza")
        p.drawString(1*inch, 0.8*inch, f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        
        p.showPage()
        p.save()
        
        buffer.seek(0)
        response = make_response(buffer.getvalue())
        response.headers['Content-Type'] = 'application/pdf'
        response.headers['Content-Disposition'] = f'attachment; filename=compra_{compra_id}.pdf'
        
        return response
        
    except Exception as e:
        flash(f"Error al generar PDF: {e}", "error")
        return redirect(url_for('mis_compras'))
    finally:
        if conn:
            conn.close()


# =======================
# CERRAR SESIÓN
# =======================
@app.route("/logout")
def logout():
    session.clear()
    flash("Has cerrado sesion correctamente", "info")
    return redirect(url_for("login"))

# =======================
# MANEJO DE ERRORES
# =======================
@app.errorhandler(404)
def not_found(error):
    return render_template('login.html', error="Pagina no encontrada"), 404

@app.errorhandler(500)
def internal_error(error):
    return render_template('login.html', error="Error interno del servidor"), 500

if __name__ == "__main__":
    app.run(debug=True, host='0.0.0.0', port=5000)