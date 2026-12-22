import java.io.ObjectInputStream;
import java.io.InputStream;
import java.security.MessageDigest;
import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.SSLSession;
import javax.servlet.http.HttpServletRequest;
import java.sql.Connection;
import java.sql.Statement;
import org.springframework.jdbc.core.JdbcTemplate;
import javax.persistence.EntityManager;

public class Ejemplos {

    public void badSqli(HttpServletRequest request, Connection conn) throws Exception {
        String id = request.getParameter("id");
        Statement st = conn.createStatement();
        // ruleid: java-sqli-concat
        st.executeQuery("SELECT * FROM users WHERE id = " + id);
    }

    public void okSqliParam(HttpServletRequest request, Connection conn) throws Exception {
        String id = request.getParameter("id");
        // ok: java-sqli-concat
        conn.prepareStatement("SELECT * FROM users WHERE id = ?");
    }

    public void okSqliConst(Connection conn) throws Exception {
        Statement st = conn.createStatement();
        // ok: java-sqli-concat
        st.executeQuery("SELECT * FROM users WHERE active = 1");
    }

    public void badSqliJdbc(HttpServletRequest request, JdbcTemplate jdbc) throws Exception {
        String name = request.getParameter("name");
        // ruleid: java-sqli-concat
        jdbc.query("SELECT * FROM users WHERE name = '" + name + "'", (rs, i) -> rs.getString("name"));
    }

    public void okSqliJdbc(HttpServletRequest request, JdbcTemplate jdbc) throws Exception {
        String name = request.getParameter("name");
        // ok: java-sqli-concat
        jdbc.query("SELECT * FROM users WHERE name = ?", (rs, i) -> rs.getString("name"), name);
    }

    public void okSqliJdbcConst(JdbcTemplate jdbc) throws Exception {
        // ok: java-sqli-concat
        jdbc.query("SELECT * FROM users WHERE active = 1", (rs, i) -> rs.getString("name"));
    }

    public void badCmd(HttpServletRequest request) throws Exception {
        String cmd = request.getParameter("cmd");
        // ruleid: java-command-injection
        Runtime.getRuntime().exec(cmd);
    }

    public void okCmdConst() throws Exception {
        // ok: java-command-injection
        Runtime.getRuntime().exec("ls -la");
    }

    public void okCmdParsed(HttpServletRequest request) throws Exception {
        int id = Integer.parseInt(request.getParameter("id"));
        // ok: java-command-injection
        Runtime.getRuntime().exec("kill " + id);
    }

    public void badDeser(HttpServletRequest request) throws Exception {
        InputStream is = request.getInputStream();
        ObjectInputStream ois = new ObjectInputStream(is);
        // ruleid: java-insecure-deserialization
        Object obj = ois.readObject();
    }

    public void okDeserConst() throws Exception {
        // ok: java-insecure-deserialization
        String safe = "hola";
        System.out.println(safe);
    }

    public void okDeserNoRead(ObjectInputStream ois) throws Exception {
        // ok: java-insecure-deserialization
        ois.close();
    }

    public void badHash() throws Exception {
        // ruleid: java-weak-hash-password
        MessageDigest md = MessageDigest.getInstance("MD5");
        md.update("secret".getBytes());
    }

    public void okHash() throws Exception {
        // ok: java-weak-hash-password
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        md.update("secret".getBytes());
    }

    public void okHashConst() throws Exception {
        String algo = "SHA-256";
        // ok: java-weak-hash-password
        MessageDigest md = MessageDigest.getInstance(algo);
        md.update("secret".getBytes());
    }

    public void badHostnameVerifier() {
        // ruleid: java-insecure-hostname-verifier
        HostnameVerifier verifier = (hostname, session) -> true;
        System.out.println(verifier);
    }

    public void okHostnameVerifier() {
        // ok: java-insecure-hostname-verifier
        HostnameVerifier verifier = (hostname, session) -> hostname.equals("example.com");
        System.out.println(verifier);
    }

    public void okHostnameVerifierDefault() {
        // ok: java-insecure-hostname-verifier
        HostnameVerifier verifier = javax.net.ssl.HttpsURLConnection.getDefaultHostnameVerifier();
        System.out.println(verifier);
    }
}

class ControladorSpring {
    public List buscar(@RequestParam String nombre, JdbcTemplate jdbc) {
        // ruleid: java-sqli-concat
        jdbc.query("SELECT * FROM t WHERE n = '" + nombre + "'", mapa);
        // ok: java-sqli-concat
        return jdbc.query("SELECT * FROM t WHERE n = ?", mapa, nombre);
    }

    public Object porNumero(@PathVariable int id, JdbcTemplate jdbc) {
        // ok: java-sqli-concat
        return jdbc.query("SELECT * FROM t WHERE id = " + id, mapa);
    }

    void normal() {
        // ok: java-insecure-hostname-verifier
        filtrar((a, b) -> true);
    }
}
