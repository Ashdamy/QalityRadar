package main

import (
	"crypto/tls"
	"database/sql"
	"fmt"
	"io/ioutil"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
)

func badSqli(w http.ResponseWriter, r *http.Request, db *sql.DB) {
	name := r.URL.Query().Get("name")
	// ruleid: go-sqli-concat
	db.Query("SELECT * FROM users WHERE name = '" + name + "'")
}

func okSqliParam(w http.ResponseWriter, r *http.Request, db *sql.DB) {
	name := r.URL.Query().Get("name")
	// ok: go-sqli-concat
	db.Query("SELECT * FROM users WHERE name = ?", name)
}

func okSqliConst(db *sql.DB) {
	// ok: go-sqli-concat
	db.Query("SELECT * FROM users WHERE active = 1")
}

func badSqliPost(w http.ResponseWriter, r *http.Request, db *sql.DB) {
	id := r.FormValue("id")
	// ruleid: go-sqli-concat
	db.Exec("DELETE FROM users WHERE id = " + id)
}

func okSqliAtoi(w http.ResponseWriter, r *http.Request, db *sql.DB) {
	idStr := r.FormValue("id")
	id, err := strconv.Atoi(idStr)
	if err != nil {
		return
	}
	q := fmt.Sprintf("SELECT * FROM users WHERE id = %d", id)
	// ok: go-sqli-concat
	db.Exec(q)
}

func okSqliConstFmt(db *sql.DB) {
	q := fmt.Sprintf("SELECT * FROM users WHERE id = %d", 1)
	// ok: go-sqli-concat
	db.Exec(q)
}

func badCmd(w http.ResponseWriter, r *http.Request) {
	cmd := r.URL.Query().Get("cmd")
	// ruleid: go-command-injection
	exec.Command("sh", "-c", cmd).Run()
}

func okCmdConst() {
	// ok: go-command-injection
	exec.Command("sh", "-c", "ls -la").Run()
}

func okCmdArg(w http.ResponseWriter, r *http.Request) {
	name := r.URL.Query().Get("name")
	// ok: go-command-injection
	exec.Command("echo", name).Run()
}

func badRedirect(w http.ResponseWriter, r *http.Request) {
	next := r.FormValue("next")
	// ruleid: go-open-redirect
	http.Redirect(w, r, next, http.StatusFound)
}

func okRedirectConst(w http.ResponseWriter, r *http.Request) {
	// ok: go-open-redirect
	http.Redirect(w, r, "/inicio", http.StatusFound)
}

func okRedirectFixed(w http.ResponseWriter, r *http.Request) {
	target := "/perfil"
	// ok: go-open-redirect
	http.Redirect(w, r, target, http.StatusFound)
}

func badPath(w http.ResponseWriter, r *http.Request) {
	name := r.URL.Query().Get("file")
	// ruleid: go-path-traversal-open
	os.Open(name)
}

func okPathBase(w http.ResponseWriter, r *http.Request) {
	name := filepath.Base(r.URL.Query().Get("file"))
	// ok: go-path-traversal-open
	os.Open("/var/data/" + name)
}

func okPathConst() {
	// ok: go-path-traversal-open
	os.Open("/etc/app/config.json")
}

func badSSRF(w http.ResponseWriter, r *http.Request) {
	url := r.URL.Query().Get("url")
	// ruleid: go-ssrf-request
	http.Get(url)
}

func okSSRFConst() {
	// ok: go-ssrf-request
	http.Get("https://example.com/health")
}

func okSSRFLocal() {
	endpoint := "https://internal/status"
	// ok: go-ssrf-request
	http.Get(endpoint)
}

func badTLS() {
	// ruleid: go-insecure-tls-skip-verify
	cfg := &tls.Config{InsecureSkipVerify: true}
	_ = cfg
}

func okTLS() {
	// ok: go-insecure-tls-skip-verify
	cfg := &tls.Config{InsecureSkipVerify: false}
	_ = cfg
}

func okTLSDefault() {
	// ok: go-insecure-tls-skip-verify
	cfg := &tls.Config{MinVersion: tls.VersionTLS12}
	_ = cfg
}

func okReadFileConst() {
	// ok: go-path-traversal-open
	ioutil.ReadFile("/etc/hosts")
}

func conGin(c *gin.Context, db *sql.DB) {
	id := c.Query("id")
	// ruleid: go-sqli-concat
	db.Query("SELECT * FROM t WHERE id = " + id)
	// ruleid: go-sqli-concat
	db.Query(fmt.Sprintf("SELECT * FROM t WHERE id = %s", id))
	// ok: go-sqli-concat
	db.Query("SELECT * FROM t WHERE id = ?", id)
	// ok: go-ssrf-request
	http.Get("https://api.ejemplo.com/usuarios/" + id)
	// ruleid: go-ssrf-request
	http.Get(c.Query("url"))
	// ok: go-open-redirect
	c.Redirect(302, "/usuarios/"+id)
	// ruleid: go-open-redirect
	c.Redirect(302, id)
}
