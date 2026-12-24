package app.hilights;

import android.animation.ValueAnimator;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.View;
import android.widget.RemoteViews;

import java.util.ArrayList;
import java.util.List;

/** Widget de la pantalla de inicio: los moods que se eligieron al ponerlo. Un toque lo aplica. */
public class WidgetMoods extends AppWidgetProvider {
    private static final String APLICAR = "app.hilights.APLICAR";
    static final int MAXIMO = 8;
    private static final int BORDE = 6;  // el margen alrededor de los moods, en dp
    private static final int NOMBRE = 19;  // lo que ocupa el nombre debajo del círculo, en dp

    static void dibujarTodos(Context c) {
        AppWidgetManager w = AppWidgetManager.getInstance(c);
        for (int id : w.getAppWidgetIds(new ComponentName(c, WidgetMoods.class))) dibujar(c, w, id);
    }

    /** Los moods de un widget y cómo se acomodan. Tamaños en dp. */
    private static final class Medidas {
        final List<Datos.Mood> moods = new ArrayList<>();
        final int ancho, alto, columnas, filas, celdaAncho, celdaAlto, circulo;
        final boolean nombres;

        Medidas(Context c, AppWidgetManager w, int id) {
            List<String> elegidos = Datos.elegidos(c, id);
            for (Datos.Mood m : Datos.moods(c)) if (elegidos.contains(m.nombre)) moods.add(m);
            // Tamaño con el celular parado, sin los bordes. Si el escritorio no lo dice, el de fábrica (4x1)
            Bundle o = w.getAppWidgetOptions(id);
            int a = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 0);
            int b = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 0);
            ancho = (a > 0 ? a : 320) - 2 * BORDE;
            alto = (b > 0 ? b : 80) - 2 * BORDE;
            columnas = columnas(moods.size(), ancho, alto);
            filas = (moods.size() + columnas - 1) / columnas;
            celdaAncho = ancho / columnas;
            celdaAlto = alto / Math.max(1, filas);
            nombres = conNombres(celdaAncho, celdaAlto);
            circulo = Math.max(20, Math.min(76, circulo(celdaAncho, celdaAlto)));
        }
    }

    // ---- el humo: se expande al tocar un mood y después queda quieto y mate

    private static volatile long empezo = 0;  // cuándo salió el que se está expandiendo; 0: está quieto
    private static int[] antes = {};  // los colores que tapa

    /** Cambia el humo sin animarlo (se ve en el próximo dibujo). */
    static synchronized void humo(Context c, int[] colores, String mood) {
        empezo = 0;
        Datos.guardarHumo(c, colores, mood);
    }

    private static synchronized long expandir(Context c, Datos.Mood m) {
        antes = Datos.humo(c);
        Datos.guardarHumo(c, Humo.colores(m.colores), m.nombre);
        return empezo = SystemClock.uptimeMillis();
    }

    /** El humo de un widget en este momento, o null si no lleva. */
    private static Bitmap imagen(Context c, Medidas m, float escala) {
        int[] colores = Datos.humo(c);
        long hace = SystemClock.uptimeMillis() - empezo;
        int lugar = Datos.nombres(m.moods).indexOf(Datos.moodDelHumo(c));
        boolean creciendo = empezo != 0 && hace < Humo.TOTAL && lugar >= 0;
        if (colores.length == 0 && !(creciendo && antes.length > 0)) return null;
        float ancho = m.ancho + 2 * BORDE, alto = m.alto + 2 * BORDE;
        int[] t = Humo.tamano(ancho, alto);
        Bitmap chico;
        if (creciendo) {
            float x = BORDE + m.celdaAncho * (lugar % m.columnas + .5f);
            float y = BORDE + m.celdaAlto * (lugar / m.columnas + .5f) - (m.nombres ? NOMBRE / 2f : 0);
            Bitmap viejo = antes.length == 0 ? null : Humo.cuadro(t[0], t[1], antes, 0, .5f, .5f, Humo.QUIETO, null, Humo.MATE);
            chico = Humo.cuadro(t[0], t[1], colores, 0, x / ancho, y / alto, (int) hace, viejo, Humo.MATE);
        } else {
            chico = Humo.cuadro(t[0], t[1], colores, 0, .5f, .5f, Humo.QUIETO, null, Humo.MATE);
        }
        Bitmap b = Bitmap.createBitmap(Math.round(ancho * escala), Math.round(alto * escala), Bitmap.Config.ARGB_8888);
        Humo.estirar(new Canvas(b), chico, b.getWidth(), b.getHeight(), 24 * escala);
        return b;
    }

    /** Un cuadro de la expansión: cambia solo el humo. */
    private static synchronized void avanzar(Context c) {
        AppWidgetManager w = AppWidgetManager.getInstance(c);
        for (int id : w.getAppWidgetIds(new ComponentName(c, WidgetMoods.class))) {
            RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget);
            v.setImageViewBitmap(R.id.humo, imagen(c, new Medidas(c, w, id), 1));
            w.partiallyUpdateAppWidget(id, v);
        }
    }

    /** Toda la expansión. Se corta si se tocó otro mood o si falló. */
    private static void animar(Context c, long mio) {
        while (empezo == mio && SystemClock.uptimeMillis() - mio < Humo.TOTAL) {
            long t = SystemClock.uptimeMillis();
            avanzar(c);
            SystemClock.sleep(Math.max(10, 66 - (SystemClock.uptimeMillis() - t)));
        }
        if (empezo != mio) return;
        dibujarTodos(c);
    }

    static synchronized void dibujar(Context c, AppWidgetManager w, int id) {
        Medidas t = new Medidas(c, w, id);
        List<Datos.Mood> moods = t.moods;
        int columnas = t.columnas;
        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget);
        v.removeAllViews(R.id.filas);
        v.setViewVisibility(R.id.vacio, moods.isEmpty() ? View.VISIBLE : View.GONE);
        Intent elegir = new Intent(c, ElegirMoods.class).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id)
                .setData(Uri.parse("hilights://elegir/" + id));
        v.setOnClickPendingIntent(R.id.vacio, PendingIntent.getActivity(c, 0, elegir,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        v.setImageViewBitmap(R.id.humo, imagen(c, t, 2));
        String puesto = Datos.moodDelHumo(c);
        String[] estado = Datos.estado(c);
        for (int f = 0; f < t.filas; f++) {
            RemoteViews fila = new RemoteViews(c.getPackageName(), R.layout.widget_fila);
            for (int i = f * columnas; i < (f + 1) * columnas; i++) {
                if (i < moods.size()) {
                    fila.addView(R.id.fila, boton(c, moods.get(i), estado, t.circulo, t.nombres, moods.get(i).nombre.equals(puesto)));
                } else {  // lugar vacío: los de abajo quedan alineados con los de arriba
                    RemoteViews hueco = new RemoteViews(c.getPackageName(), R.layout.widget_mood);
                    hueco.setViewVisibility(R.id.mood, View.INVISIBLE);
                    fila.addView(R.id.fila, hueco);
                }
            }
            v.addView(R.id.filas, fila);
        }
        w.updateAppWidget(id, v);
    }

    /** En un lugar muy chico va solo el círculo. */
    private static boolean conNombres(int ancho, int alto) {
        return alto >= 50 && ancho >= 40;
    }

    /** El círculo más grande que entra en un lugar de ese tamaño, en dp. */
    private static int circulo(int ancho, int alto) {
        return Math.min(ancho - 10, alto - (conNombres(ancho, alto) ? NOMBRE + 6 : 8));
    }

    /** La cantidad de columnas que deja los círculos más grandes; si empatan, la que deja menos huecos. */
    static int columnas(int cuantos, int ancho, int alto) {
        int mejor = 1, lado = Integer.MIN_VALUE, huecos = 0;
        for (int n = 1; n <= cuantos; n++) {
            int filas = (cuantos + n - 1) / n;
            int l = circulo(ancho / n, alto / filas), h = filas * n - cuantos;
            if (l > lado || l == lado && h < huecos) {
                mejor = n;
                lado = l;
                huecos = h;
            }
        }
        return mejor;
    }

    private static RemoteViews boton(Context c, Datos.Mood m, String[] estado, int circulo, boolean nombres, boolean puesto) {
        RemoteViews b = new RemoteViews(c.getPackageName(), R.layout.widget_mood);
        b.setImageViewBitmap(R.id.circulo, Dibujo.circulo(c, m.colores, circulo, puesto));
        b.setViewVisibility(R.id.nombre, nombres ? View.VISIBLE : View.GONE);
        String texto = m.nombre;
        if (estado != null && estado[1].equals(m.nombre)) {
            texto = estado[0].equals(Datos.APLICANDO) ? "Aplicando…" : estado[0].equals(Datos.LISTO) ? "Listo" : "Falló";
        }
        b.setTextViewText(R.id.nombre, texto);
        b.setContentDescription(R.id.mood, "Aplicar " + m.nombre);
        Intent i = new Intent(c, WidgetMoods.class).setAction(APLICAR).putExtra("mood", m.nombre)
                .setData(Uri.fromParts("hilights-mood", m.nombre, null));
        b.setOnClickPendingIntent(R.id.mood, PendingIntent.getBroadcast(c, 0, i,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        return b;
    }

    @Override
    public void onReceive(Context c, Intent i) {
        if (APLICAR.equals(i.getAction())) {
            String mood = i.getStringExtra("mood");
            if (mood == null) return;
            long mio = 0;
            for (Datos.Mood m : Datos.moods(c)) if (m.nombre.equals(mood)) mio = expandir(c, m);
            AplicarMood.pedir(c, mood);
            if (mio == 0) return;
            if (!ValueAnimator.areAnimatorsEnabled()) {
                empezo = 0;
                dibujarTodos(c);
                return;
            }
            long este = mio;
            PendingResult seguir = goAsync();  // Android espera a que termine la expansión
            new Thread(() -> {
                try {
                    animar(c, este);
                } finally {
                    if (seguir != null) seguir.finish();
                }
            }).start();
        } else {
            super.onReceive(c, i);
        }
    }

    @Override
    public void onUpdate(Context c, AppWidgetManager w, int[] ids) {
        for (int id : ids) dibujar(c, w, id);
    }

    @Override
    public void onAppWidgetOptionsChanged(Context c, AppWidgetManager w, int id, Bundle opciones) {
        dibujar(c, w, id);
    }

    @Override
    public void onDeleted(Context c, int[] ids) {
        for (int id : ids) Datos.olvidar(c, id);
    }
}
