<?php

function bad_sqli_get($conn) {
    $name = $_GET["name"];
    // ruleid: php-sqli-concat
    mysqli_query($conn, "SELECT * FROM users WHERE name = '" . $name . "'");
}

function ok_sqli_get($conn) {
    $name = $_GET["name"];
    $safe = mysqli_real_escape_string($conn, $name);
    // ok: php-sqli-concat
    mysqli_query($conn, "SELECT * FROM users WHERE name = '" . $safe . "'");
}

function ok_sqli_const($conn) {
    // ok: php-sqli-concat
    mysqli_query($conn, "SELECT * FROM users WHERE active = 1");
}

function bad_sqli_post($db) {
    $id = $_POST["id"];
    // ruleid: php-sqli-concat
    $db->query("SELECT * FROM users WHERE id = " . $id);
}

function ok_sqli_post($db) {
    $id = intval($_POST["id"]);
    // ok: php-sqli-concat
    $db->query("SELECT * FROM users WHERE id = " . $id);
}

function ok_sqli_param($db, $id) {
    $safe = (int) $id;
    // ok: php-sqli-concat
    $db->query("SELECT * FROM users WHERE id = " . $safe);
}

function bad_cmd($cmd) {
    $cmd = $_GET["cmd"];
    // ruleid: php-command-injection
    system($cmd);
}

function ok_cmd_escaped() {
    $cmd = $_GET["cmd"];
    $safe = escapeshellarg($cmd);
    // ok: php-command-injection
    system($safe);
}

function ok_cmd_const() {
    // ok: php-command-injection
    system("ls -la");
}

function bad_eval() {
    $code = $_POST["code"];
    // ruleid: php-eval-injection
    eval($code);
}

function ok_eval_int() {
    $n = intval($_POST["n"]);
    // ok: php-eval-injection
    eval('$x = ' . $n . ';');
}

function ok_eval_const() {
    // ok: php-eval-injection
    eval('$x = 1;');
}

function bad_include() {
    $page = $_GET["page"];
    // ruleid: php-file-include
    include($page);
}

function ok_include_basename() {
    $page = basename($_GET["page"]);
    // ok: php-file-include
    include($page);
}

function ok_include_const() {
    // ok: php-file-include
    include("header.php");
}

function bad_xss() {
    $name = $_GET["name"];
    // ruleid: php-xss-echo
    echo $name;
}

function ok_xss_htmlspecialchars() {
    $name = htmlspecialchars($_GET["name"]);
    // ok: php-xss-echo
    echo $name;
}

function ok_xss_const() {
    $name = "visitante";
    // ok: php-xss-echo
    echo $name;
}

function bad_unserialize() {
    $data = $_COOKIE["data"];
    // ruleid: php-unserialize
    $obj = unserialize($data);
}

function ok_unserialize_const() {
    $data = 'a:1:{s:1:"a";s:1:"b";}';
    // ok: php-unserialize
    $obj = unserialize($data);
}

function ok_unserialize_json() {
    $data = $_COOKIE["data"];
    // ok: php-unserialize
    $obj = json_decode($data, true);
}

function bad_redirect() {
    $url = $_GET["next"];
    // ruleid: php-open-redirect
    header("Location: " . $url);
}

function ok_redirect_const() {
    // ok: php-open-redirect
    header("Location: /inicio");
}

function ok_redirect_int() {
    $id = intval($_GET["id"]);
    // ok: php-open-redirect
    header("Location: /item?id=" . $id);
}

function bad_ssrf() {
    $url = $_GET["url"];
    // ruleid: php-ssrf-file-get-contents
    $body = file_get_contents($url);
}

function ok_ssrf_const() {
    // ok: php-ssrf-file-get-contents
    $body = file_get_contents("https://example.com/status");
}

function ok_ssrf_basename() {
    $name = basename($_GET["name"]);
    // ok: php-ssrf-file-get-contents
    $body = file_get_contents("/data/" . $name);
}

function bad_hash($password) {
    // ruleid: php-weak-hash-password
    $h = md5($password);
    return $h;
}

function ok_hash_password() {
    $password = $_POST["password"];
    // ok: php-weak-hash-password
    $h = password_hash($password, PASSWORD_DEFAULT);
    return $h;
}

function ok_hash_checksum($data) {
    // ok: php-weak-hash-password
    $h = md5($data);
    return $h;
}
// ok: php-open-redirect
header("Location: /usuarios/" . $_GET['id']);
// ok: php-open-redirect
header("X-Pagina: " . $_GET['pagina']);
// ruleid: php-open-redirect
header("Location: " . $_GET['volver']);
