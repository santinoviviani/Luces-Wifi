package app.hilights;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Lo que guardan el widget y el botón: la copia de los moods, cuáles lleva cada widget y cómo va el último toque. */
final class Datos {
    static final String ESTADO = "estado";
    static final String APLICANDO = "aplicando", LISTO = "listo", FALLO = "fallo";

    static final class Mood {
        final String nombre;
        final int[] colores;

        Mood(String nombre, int[] colores) {
            this.nombre = nombre;
            this.colores = colores;
        }
    }

    private Datos() {}

    static SharedPreferences archivo(Context c) {
        return c.getSharedPreferences("moods", Context.MODE_PRIVATE);
    }

    static List<Mood> moods(Context c) {
        List<Mood> lista = new ArrayList<>();
        try {
            JSONArray a = new JSONArray(archivo(c).getString("moods", "[]"));
            for (int i = 0; i < a.length(); i++) {
                JSONObject m = a.getJSONObject(i);
                JSONArray cs = m.getJSONArray("colores");
                int[] colores = new int[cs.length()];
                for (int k = 0; k < colores.length; k++) colores[k] = 0xFF000000 | cs.getInt(k);
                lista.add(new Mood(m.getString("nombre"), colores));
            }
        } catch (JSONException e) {
            lista.clear();
        }
        return lista;
    }

    static synchronized void guardarMoods(Context c, String json) {
        List<Mood> antes = moods(c);
        archivo(c).edit().putString("moods", json).commit();
        List<Mood> ahora = moods(c);
        if (antes.size() != ahora.size()) return;
        // Un mood renombrado queda en el mismo lugar de la lista: el widget lo sigue
        List<String> viejos = nombres(antes), nuevos = nombres(ahora);
        Map<String, String> cambios = new HashMap<>();
        for (int i = 0; i < viejos.size(); i++) {
            String v = viejos.get(i), n = nuevos.get(i);
            if (!v.equals(n) && !nuevos.contains(v) && !viejos.contains(n)) cambios.put(v, n);
        }
        if (cambios.isEmpty()) return;
        for (String clave : archivo(c).getAll().keySet()) {
            if (!clave.startsWith("widget_") && !clave.equals("botones")) continue;
            List<String> elegidos = lista(c, clave);
            for (int i = 0; i < elegidos.size(); i++) {
                String n = cambios.get(elegidos.get(i));
                if (n != null) elegidos.set(i, n);
            }
            guardar(c, clave, elegidos);
        }
    }

    static List<String> nombres(List<Mood> moods) {
        List<String> n = new ArrayList<>();
        for (Mood m : moods) n.add(m.nombre);
        return n;
    }

    static List<String> elegidos(Context c, int widget) {
        return lista(c, "widget_" + widget);
    }

    /** Los moods del botón de la barra; vacío: todos. */
    static List<String> boton(Context c) {
        List<String> n = lista(c, "botones");
        n.removeIf(String::isEmpty);  // la versión 0.4 guardaba lugares libres
        return n;
    }

    static void elegirBoton(Context c, List<String> nombres) {
        // Todos marcados: queda sin elegir, así los moods nuevos aparecen solos
        guardar(c, "botones", nombres.containsAll(nombres(moods(c))) ? new ArrayList<>() : nombres);
    }

    static final String ARRIBA = "arriba", ABAJO = "abajo", IZQUIERDA = "izquierda", DERECHA = "derecha";

    /** Contra qué borde aparece la franja de moods. */
    static String lado(Context c) {
        return archivo(c).getString("lado", ABAJO);
    }

    static void elegirLado(Context c, String lado) {
        archivo(c).edit().putString("lado", lado).commit();
    }

    private static List<String> lista(Context c, String clave) {
        List<String> n = new ArrayList<>();
        try {
            JSONArray a = new JSONArray(archivo(c).getString(clave, "[]"));
            for (int i = 0; i < a.length(); i++) n.add(a.getString(i));
        } catch (JSONException e) {
            n.clear();
        }
        return n;
    }

    static void elegir(Context c, int widget, List<String> nombres) {
        guardar(c, "widget_" + widget, nombres);
    }

    private static void guardar(Context c, String clave, List<String> nombres) {
        archivo(c).edit().putString(clave, new JSONArray(nombres).toString()).commit();
    }

    static void olvidar(Context c, int widget) {
        archivo(c).edit().remove("widget_" + widget).commit();
    }

    // ---- el humo del widget: los colores y de qué mood salió ("": de las luces, al cerrar la app)

    static int[] humo(Context c) {
        String s = archivo(c).getString("humo", "");
        if (s.isEmpty()) return new int[0];
        String[] p = s.split(",");
        int[] n = new int[p.length];
        for (int i = 0; i < n.length; i++) n[i] = Integer.parseInt(p[i]);
        return n;
    }

    static String moodDelHumo(Context c) {
        return archivo(c).getString("humo_mood", "");
    }

    static void guardarHumo(Context c, int[] colores, String mood) {
        StringBuilder s = new StringBuilder();
        for (int x : colores) s.append(s.length() > 0 ? "," : "").append(x);
        archivo(c).edit().putString("humo", s.toString()).putString("humo_mood", mood).commit();
    }

    // ---- por qué falló el último mood, hasta que se vuelva a usar la barra o el widget ("": no falló)

    static String falla(Context c) {
        return archivo(c).getString("falla", "");
    }

    static void guardarFalla(Context c, String texto) {
        archivo(c).edit().putString("falla", texto).commit();
    }

    // ---- cómo va el último toque: "paso\nmood\ntexto"

    static void estado(Context c, String paso, String mood, String texto) {
        archivo(c).edit().putString(ESTADO, paso + "\n" + mood + "\n" + texto)
                .putLong("estado_hora", System.currentTimeMillis()).commit();
    }

    static void borrarEstado(Context c) {
        archivo(c).edit().remove(ESTADO).commit();
    }

    /** {paso, mood, texto}, o null. Uno viejo no cuenta (por si Android cortó la app a la mitad). */
    static String[] estado(Context c) {
        String s = archivo(c).getString(ESTADO, null);
        if (s == null || System.currentTimeMillis() - archivo(c).getLong("estado_hora", 0) > 60000) return null;
        String[] p = s.split("\n", 3);
        return p.length == 3 ? p : null;
    }
}
