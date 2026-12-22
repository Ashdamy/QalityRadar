import os
import subprocess
import pickle
import yaml
import hashlib
import jwt
import requests
import httpx
import urllib.request
from flask import request, render_template_string, redirect, send_file, Flask
from markupsafe import Markup
from sqlalchemy import text
from django.shortcuts import redirect as django_redirect
from django.http import HttpResponseRedirect
from django.utils.safestring import mark_safe
from django.utils.safestring import mark_safe as django_mark_safe
from django.utils.html import escape

app = Flask(__name__)


# py-sqli
def sql_mal(cursor):
    nombre = request.args.get("n")
    # ruleid: py-sqli
    cursor.execute("SELECT * FROM usuarios WHERE nombre = '" + nombre + "'")

def sql_mal_raw(modelo):
    filtro = request.GET["q"]
    # ruleid: py-sqli
    modelo.objects.raw("SELECT * FROM tabla WHERE id = %s" % filtro)

def sql_mal_text():
    nombre = request.args.get("n")
    # ruleid: py-sqli
    text("SELECT * FROM usuarios WHERE nombre = '" + nombre + "'")

def sql_mal_extra(modelo):
    filtro = request.values["q"]
    # ruleid: py-sqli
    modelo.objects.extra(where=["nombre = '" + filtro + "'"])

def sql_bien_param(cursor):
    nombre = request.args.get("n")
    # ok: py-sqli
    cursor.execute("SELECT * FROM usuarios WHERE nombre = %s", (nombre,))

def sql_bien_fijo(cursor):
    # ok: py-sqli
    cursor.execute("SELECT * FROM usuarios WHERE activo = 1")


# py-command-injection
def cmd_mal():
    host = request.args.get("host")
    # ruleid: py-command-injection
    subprocess.run("ping -c 1 " + host, shell=True)

def cmd_mal_system():
    archivo = request.form["archivo"]
    # ruleid: py-command-injection
    os.system("cat " + archivo)

def cmd_bien_lista():
    host = request.args.get("host")
    # ok: py-command-injection
    subprocess.run(["ping", "-c", "1", host])

def cmd_bien_fijo():
    # ok: py-command-injection
    os.system("echo hola")


# py-eval-exec
def eval_mal():
    expresion = request.args.get("expr")
    # ruleid: py-eval-exec
    eval(expresion)

def exec_mal():
    codigo = request.json["codigo"]
    # ruleid: py-eval-exec
    exec(codigo)

def eval_bien():
    # ok: py-eval-exec
    eval("1 + 1")

def eval_bien_entero():
    n = request.args.get("n")
    # ok: py-eval-exec
    eval("int(%d)" % int(n))


# py-deserialization
def pickle_mal():
    datos = request.data
    # ruleid: py-deserialization
    pickle.loads(datos)

def yaml_mal():
    texto = request.form["config"]
    # ruleid: py-deserialization, py-yaml-unsafe-load
    yaml.load(texto)

def yaml_bien_seguro():
    texto = request.form["config"]
    # ok: py-deserialization
    yaml.load(texto, Loader=yaml.SafeLoader)

def pickle_bien_fijo():
    # ok: py-deserialization
    pickle.loads(b"datos-fijos")


# py-path-traversal
def open_mal():
    nombre = request.args.get("archivo")
    # ruleid: py-path-traversal
    open("/var/app/docs/" + nombre)

def send_file_mal():
    nombre = request.args.get("archivo")
    # ruleid: py-path-traversal
    send_file("/var/app/docs/" + nombre)

def open_bien_basename():
    nombre = request.args.get("archivo")
    # ok: py-path-traversal
    open("/var/app/docs/" + os.path.basename(nombre))

def open_bien_fijo():
    # ok: py-path-traversal
    open("/etc/hostname")


# py-xss-render-template
def template_mal():
    nombre = request.args.get("nombre")
    # ruleid: py-xss-render-template
    render_template_string("<h1>Hola " + nombre + "</h1>")

def template_mal_fstring():
    nombre = request.args.get("nombre")
    # ruleid: py-xss-render-template
    render_template_string(f"<p>{nombre}</p>")

def template_bien_fija():
    # ok: py-xss-render-template
    render_template_string("<h1>Hola</h1>")

def template_bien_variable():
    nombre = request.args.get("nombre")
    # ok: py-xss-render-template
    render_template_string("<h1>Hola {{ nombre }}</h1>", nombre=nombre)


# py-xss-mark-safe
def marksafe_mal():
    comentario = request.args.get("comentario")
    # ruleid: py-xss-mark-safe
    mark_safe("<p>" + comentario + "</p>")

def marksafe_mal_calificado():
    comentario = request.headers.get("X-Comentario")
    # ruleid: py-xss-mark-safe
    django_mark_safe("<p>" + comentario + "</p>")

def marksafe_bien_escape():
    comentario = request.args.get("comentario")
    # ok: py-xss-mark-safe
    mark_safe("<p>" + escape(comentario) + "</p>")

def marksafe_bien_fijo():
    # ok: py-xss-mark-safe
    mark_safe("<p>Texto fijo</p>")


# py-ssrf
def ssrf_requests_mal():
    url = request.args.get("url")
    # ruleid: py-ssrf
    requests.get(url)

def ssrf_httpx_mal():
    url = request.form["url"]
    # ruleid: py-ssrf
    httpx.post(url)

def ssrf_urllib_mal():
    url = request.args.get("url")
    # ruleid: py-ssrf
    urllib.request.urlopen(url)

def ssrf_bien_fija():
    # ok: py-ssrf
    requests.get("https://api.ejemplo.com/datos")

def ssrf_bien_lista():
    ident = request.args.get("id")
    # ok: py-ssrf
    requests.get("https://api.ejemplo.com/item/" + str(int(ident)))


# py-open-redirect
def redirect_mal():
    destino = request.args.get("next")
    # ruleid: py-open-redirect
    redirect(destino)

def redirect_django_mal():
    destino = request.POST["next"]
    # ruleid: py-open-redirect
    django_redirect(destino)

def redirect_bien_fijo():
    # ok: py-open-redirect
    redirect("/inicio")

def redirect_bien_fijo_http():
    # ok: py-open-redirect
    HttpResponseRedirect("/panel")


# py-weak-password-hash
def hash_mal(password):
    # ruleid: py-weak-password-hash
    return hashlib.md5(password.encode()).hexdigest()

def hash_mal_sha1(contrasena):
    # ruleid: py-weak-password-hash
    return hashlib.sha1(contrasena.encode()).hexdigest()

def hash_mal_new(password):
    # ruleid: py-weak-password-hash
    return hashlib.new("md5", password.encode())

def hash_bien_bcrypt(password):
    import bcrypt
    # ok: py-weak-password-hash
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt())

def hash_bien_archivo():
    # ok: py-weak-password-hash
    return hashlib.md5(b"contenido del archivo")


# py-tls-verify-false
def tls_mal():
    # ruleid: py-tls-verify-false
    return requests.get("https://api.ejemplo.com", verify=False)

def tls_mal_httpx():
    # ruleid: py-tls-verify-false
    return httpx.get("https://api.ejemplo.com", verify=False)

def tls_bien():
    # ok: py-tls-verify-false
    return requests.get("https://api.ejemplo.com")

def tls_bien_true():
    # ok: py-tls-verify-false
    return requests.get("https://api.ejemplo.com", verify=True)


# py-debug-enabled
def debug_mal():
    # ruleid: py-debug-enabled
    app.run(debug=True)

def debug_mal_settings():
    # ruleid: py-debug-enabled
    DEBUG = True

def debug_bien():
    # ok: py-debug-enabled
    app.run(debug=False)

def debug_bien_otro():
    # ok: py-debug-enabled
    app.run(host="127.0.0.1", port=5000)


# py-jwt-insecure
def jwt_mal_none(token):
    # ruleid: py-jwt-insecure
    return jwt.decode(token, options={"verify_signature": False})

def jwt_mal_none_extra(token):
    # ruleid: py-jwt-insecure
    return jwt.decode(token, options={"verify_signature": False, "verify_aud": False})

def jwt_mal_algoritmo(token, clave):
    # ruleid: py-jwt-insecure
    return jwt.decode(token, clave, algorithms=["none"])

def jwt_mal_lista(token, clave):
    # ruleid: py-jwt-insecure
    return jwt.decode(token, clave, algorithms=["HS256", "none"])

def jwt_bien(token, clave):
    # ok: py-jwt-insecure
    return jwt.decode(token, clave, algorithms=["HS256"])

def jwt_bien_verifica(token, clave):
    # ok: py-jwt-insecure
    return jwt.decode(token, clave, algorithms=["RS256"], options={"verify_signature": True})


# --- Codigo normal que no debe avisar ----------------------------------------
def normal(request, db, requests, redirect):
    # ok: py-sqli
    db.execute("SELECT * FROM t WHERE id = %s", (request.args["id"],))
    # ok: py-sqli
    db.execute(consulta_de(request.user))
    # ok: py-ssrf
    requests.get("https://api.ejemplo.com/usuarios/" + request.args["id"])
    # ok: py-ssrf
    requests.get(f"https://api.ejemplo.com/usuarios/{request.args['id']}")
    # ruleid: py-ssrf
    requests.get(request.args["url"])
    # ok: py-open-redirect
    redirect(request.path)
    # ok: py-open-redirect
    redirect("/usuarios/" + request.args["id"])
    # ok: py-tls-verify-false
    # ruleid: py-jwt-insecure
    jwt.decode(token, verify=False)
    # ruleid: py-jwt-insecure
    jwt.decode(token, clave, verify=False)
    # ok: py-sqli
    db.execute(select(Usuario).where(Usuario.id == request.args["id"]))
    # ruleid: py-sqli
    db.execute("SELECT * FROM t WHERE n = '{}'".format(request.args.get("n").strip()))
    # ok: py-open-redirect
    redirect(buscar_destino(request.args["id"]))
    # ruleid: py-yaml-unsafe-load
    yaml.load(archivo)
    # ok: py-yaml-unsafe-load
    yaml.load(archivo, Loader=yaml.SafeLoader)
    # ok: py-open-redirect
    redirect(cache.get(request.args["id"]))
