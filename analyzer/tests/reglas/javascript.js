const child_process = require('child_process');
const cp = require('child_process');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const crypto = require('crypto');
const axios = require('axios');
const http = require('http');
const https = require('https');
const needle = require('needle');
const request = require('request');
const jwt = require('jsonwebtoken');
const { createHash, createCipher } = require('crypto');

// js-sqli
function sqliBad(db) {
  const nombre = req.query.nombre;
  // ruleid: js-sqli
  db.query("SELECT * FROM usuarios WHERE nombre = '" + nombre + "'");
}

function sqliBad2(db) {
  // ruleid: js-sqli
  db.execute(`DELETE FROM t WHERE id = ${req.params.id}`);
}

function sqliGood(db) {
  const nombre = req.query.nombre;
  // ok: js-sqli
  db.query('SELECT * FROM usuarios WHERE nombre = ?', [nombre]);
}

function sqliGood2(db) {
  const id = parseInt(req.query.id, 10);
  // ok: js-sqli
  db.query('SELECT * FROM usuarios WHERE id = ' + id);
}

function sqliGood3(db) {
  // ok: js-sqli
  db.query('SELECT * FROM usuarios WHERE activo = 1');
}

// js-command-injection
function cmdBad() {
  // ruleid: js-command-injection
  child_process.exec('ls ' + req.query.dir);
}

function cmdBad2() {
  const cmd = req.body.cmd;
  // ruleid: js-command-injection
  cp.exec(cmd);
}

function cmdGood() {
  const dir = req.query.dir;
  // ok: js-command-injection
  child_process.execFile('ls', [dir]);
}

function cmdGood2() {
  const n = Number(req.query.n);
  // ok: js-command-injection
  child_process.exec('echo ' + n);
}

// js-code-injection
function codeBad() {
  // ruleid: js-code-injection
  eval(req.query.expr);
}

function codeBad2() {
  const codigo = req.body.codigo;
  // ruleid: js-code-injection
  vm.runInNewContext(codigo, {});
}

function codeGood() {
  // ok: js-code-injection
  eval('1 + 1');
}

function codeGood2() {
  const n = parseInt(req.query.n, 10);
  // ok: js-code-injection
  eval('n = ' + n);
}

function codeBad3() {
  // ruleid: js-code-injection
  return new Function('return ' + req.query.expr)();
}

function codeGood3() {
  // ok: js-code-injection
  return new Function('return 1 + 1')();
}

// js-nosql-injection-where
function nosqlWhereBad(Usuario) {
  // ruleid: js-nosql-injection-where
  Usuario.find({ $where: 'this.nombre == "' + req.query.nombre + '"' });
}

function nosqlWhereBad2(Usuario) {
  const filtro = req.body.filtro;
  // ruleid: js-nosql-injection-where
  Usuario.findOne({ $where: filtro });
}

function nosqlWhereGood(Usuario) {
  // ok: js-nosql-injection-where
  Usuario.find({ $where: 'this.edad > 18' });
}

function nosqlWhereGood2(Usuario) {
  // ok: js-nosql-injection-where
  Usuario.find({ nombre: req.query.nombre });
}

// js-nosql-injection-body
function nosqlBodyBad(Usuario) {
  // ruleid: js-nosql-injection-body
  Usuario.findOne(req.body);
}

function nosqlBodyBad2(Usuario) {
  // ruleid: js-nosql-injection-body
  Usuario.update(req.body, { activo: false });
}

function nosqlBodyGood(Usuario) {
  // ok: js-nosql-injection-body
  Usuario.findOne({ nombre: req.body.nombre });
}

function nosqlBodyGood2(Usuario) {
  const nombre = String(req.body.nombre);
  // ok: js-nosql-injection-body
  Usuario.findOne({ nombre: nombre });
}

// js-path-traversal
function pathBad() {
  // ruleid: js-path-traversal
  fs.readFile('/var/www/files/' + req.params.archivo, 'utf8', () => {});
}

function pathBad2(res) {
  // ruleid: js-path-traversal
  res.sendFile(req.query.ruta);
}

function pathGood() {
  const archivo = path.basename(req.params.archivo);
  // ok: js-path-traversal
  fs.readFile('/var/www/files/' + archivo, 'utf8', () => {});
}

function pathGood2(res) {
  // ok: js-path-traversal
  fs.readFile('/var/www/files/informe.pdf', () => {});
}

function pathBad3() {
  // ruleid: js-path-traversal
  fs.readFileSync(path.join('/var/www/files', req.query.archivo));
}

function pathGood3() {
  const archivo = path.basename(req.query.archivo);
  // ok: js-path-traversal
  fs.readFileSync(path.join('/var/www/files', archivo));
}

// js-open-redirect
function redirectBad(res) {
  // ruleid: js-open-redirect
  res.redirect(req.query.next);
}

function redirectBad2(res) {
  const destino = req.body.url;
  // ruleid: js-open-redirect
  res.redirect(destino);
}

function redirectGood(res) {
  // ok: js-open-redirect
  res.redirect('/inicio');
}

function redirectGood2(res) {
  // ok: js-open-redirect
  res.redirect('/buscar?q=' + encodeURIComponent(req.query.q));
}

// js-xss-res-send
function xssBad(res) {
  // ruleid: js-xss-res-send
  res.send('<h1>Hola ' + req.query.nombre + '</h1>');
}

function xssBad2(res) {
  const mensaje = req.body.mensaje;
  // ruleid: js-xss-res-send
  res.send(`<div>${mensaje}</div>`);
}

function xssGood(res) {
  // ok: js-xss-res-send
  res.send('<h1>Hola mundo</h1>');
}

function xssGood2(res) {
  const datos = { mensaje: req.query.mensaje };
  // ok: js-xss-res-send
  res.send(JSON.stringify(datos));
}

// js-ssrf
async function ssrfBad() {
  // ruleid: js-ssrf
  await axios.get(req.query.url);
}

async function ssrfBad2() {
  const destino = req.body.destino;
  // ruleid: js-ssrf
  await fetch(destino);
}

async function ssrfBad3() {
  // ruleid: js-ssrf
  https.get(req.query.url, () => {});
}

async function ssrfGood() {
  // ok: js-ssrf
  await axios.get('https://api.ejemplo.com/estado');
}

async function ssrfGood2() {
  const id = encodeURIComponent(req.params.id);
  // ok: js-ssrf
  await axios.get('https://api.ejemplo.com/usuarios/' + id);
}

async function ssrfBad4() {
  // ruleid: js-ssrf
  await axios.request({ url: req.query.url, method: 'get' });
}

async function ssrfGood3() {
  // ok: js-ssrf
  await axios.request({ url: 'https://api.ejemplo.com/estado', method: 'get' });
}

// js-dom-xss-location
function domBad(el) {
  // ruleid: js-dom-xss-location
  el.innerHTML = location.hash;
}

function domBad2() {
  // ruleid: js-dom-xss-location
  document.write(window.location.search);
}

function domGood(el) {
  // ok: js-dom-xss-location
  el.innerHTML = 'Contenido fijo';
}

function domGood2(el) {
  // ok: js-dom-xss-location
  el.textContent = location.hash;
}

// js-tls-reject-unauthorized
function tlsBad() {
  // ruleid: js-tls-reject-unauthorized
  return https.request({ hostname: 'ejemplo.com', rejectUnauthorized: false });
}

function tlsBad2() {
  // ruleid: js-tls-reject-unauthorized
  const opciones = { port: 443, rejectUnauthorized: false };
  return opciones;
}

function tlsGood() {
  // ok: js-tls-reject-unauthorized
  return https.request({ hostname: 'ejemplo.com', rejectUnauthorized: true });
}

function tlsGood2() {
  // ok: js-tls-reject-unauthorized
  return https.request({ hostname: 'ejemplo.com' });
}

// js-weak-password-hash
function hashBad(password) {
  // ruleid: js-weak-password-hash
  return crypto.createHash('md5').update(password).digest('hex');
}

function hashBad2() {
  const pass = req.body.password;
  // ruleid: js-weak-password-hash
  return createHash('sha1').update(pass).digest('hex');
}

function hashGood(password) {
  // ok: js-weak-password-hash
  return crypto.createHash('sha256').update(password).digest('hex');
}

function hashGood2(contenido) {
  // ok: js-weak-password-hash
  return crypto.createHash('md5').update(contenido).digest('hex');
}

// js-create-cipher
function cipherBad(key) {
  // ruleid: js-create-cipher
  return crypto.createCipher('aes-192-cbc', key);
}

function cipherBad2(key) {
  // ruleid: js-create-cipher
  return createCipher('aes-192-cbc', key);
}

function cipherGood(key, iv) {
  // ok: js-create-cipher
  return crypto.createCipheriv('aes-192-cbc', key, iv);
}

function cipherGood2(key, iv) {
  // ok: js-create-cipher
  return crypto.createDecipheriv('aes-192-cbc', key, iv);
}

// js-jwt-none-algorithm
function jwtBad(token) {
  // ruleid: js-jwt-none-algorithm
  return jwt.verify(token, 'secreto', { algorithms: ['none'] });
}

function jwtGood(token) {
  // ok: js-jwt-none-algorithm
  return jwt.verify(token, 'secreto', { algorithms: ['HS256'] });
}

function jwtGood2(token) {
  // ok: js-jwt-none-algorithm
  return jwt.verify(token, 'secreto');
}

// js-jwt-decode-verification
function jwtDecodeBad(token, req) {
  const datos = jwt.decode(token);
  // ruleid: js-jwt-decode-verification
  req.user = datos;
}

function jwtDecodeBad2(token, req) {
  // ruleid: js-jwt-decode-verification
  if (jwt.decode(token).admin) {
    return 'panel';
  }
  return 'inicio';
}

function jwtDecodeGood(token) {
  // ok: js-jwt-decode-verification
  const datos = jwt.decode(token);
  console.log(datos.sub);
}

function jwtDecodeGood2(token) {
  // ok: js-jwt-decode-verification
  const datos = jwt.verify(token, 'secreto');
  req.user = datos;
}

// js-cookie-httponly
function cookieBad(res) {
  // ruleid: js-cookie-httponly
  res.cookie('session', 'abc123');
}

function cookieBad2(res) {
  // ruleid: js-cookie-httponly
  res.cookie('session', 'abc123', { secure: true, httpOnly: false });
}

function cookieGood(res) {
  // ok: js-cookie-httponly
  res.cookie('session', 'abc123', { httpOnly: true, secure: true });
}

function cookieGood2(res) {
  // ok: js-cookie-httponly
  res.cookie('tema', 'oscuro');
}

function cookieGood3(res) {
  const opciones = { httpOnly: true, secure: true };
  // ok: js-cookie-httponly
  res.cookie('session', 'abc123', opciones);
}

// --- Codigo normal que no debe avisar ---------------------------------------
function normal(req, res, pool, axios, request) {
  // ok: js-sqli
  pool.query({ text: "SELECT * FROM t WHERE id = $1", values: [req.params.id] });
  // ok: js-ssrf
  axios.get("https://api.ejemplo.com/usuarios/" + req.params.id);
  // ok: js-ssrf
  axios.get(`https://api.ejemplo.com/usuarios/${req.params.id}`);
  // ok: js-ssrf
  axios.get(`${API}/usuarios/${req.params.id}`);
  // ok: js-ssrf
  axios({ method: "post", url: "https://api.ejemplo.com", data: req.body });
  // ruleid: js-ssrf
  axios({ method: "post", url: req.body.url });
  // ruleid: js-ssrf
  axios.get(req.query.url + "/estado");
  // ok: js-open-redirect
  res.redirect("/usuarios/" + req.params.id);
  // ok: js-open-redirect
  res.redirect(`/usuarios/${req.params.id}`);
  // ok: js-xss-res-send
  res.send(req.body);
  // ok: js-xss-res-send
  res.send({ nombre: req.body.nombre });
  // ok: js-path-traversal
  res.sendFile(req.params.archivo, { root: "publico" });
}

async function resultadosDeFunciones(req, res, db, col) {
  const usuario = await Usuario.findById(req.params.id);
  // ok: js-xss-res-send
  res.send(usuario);
  // ok: js-xss-res-send
  res.send(usuarios[req.params.id]);
  // ruleid: js-xss-res-send
  res.send("<p>" + req.query.nombre.trim() + "</p>");
  // ok: js-nosql-where-texto
  col.find({ $where: "this.activo" });
  // ruleid: js-nosql-where-texto
  col.find({ $where: `this.id == ${id}` });
}

const serialize = require("node-serialize");
function legado(req) {
  // ruleid: js-unserialize
  serialize.unserialize(req.files.datos.data.toString("utf8"));
  // ok: js-unserialize
  serialize.unserialize(leerConfiguracion());
}
