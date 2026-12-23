package app.hilights;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.widget.RemoteViews;

import java.util.ArrayList;
import java.util.List;

/** Widget de la pantalla de inicio: los moods que se eligieron al ponerlo. Un toque lo aplica. */
public class WidgetMoods extends AppWidgetProvider {
    private static final String APLICAR = "app.hilights.APLICAR";
    static final int MAXIMO = 8;
    private static final int NOMBRE = 19;  // lo que ocupa el nombre debajo del círculo, en dp

    static void dibujarTodos(Context c) {
        AppWidgetManager w = AppWidgetManager.getInstance(c);
        for (int id : w.getAppWidgetIds(new ComponentName(c, WidgetMoods.class))) dibujar(c, w, id);
    }

    static void dibujar(Context c, AppWidgetManager w, int id) {
        List<String> elegidos = Datos.elegidos(c, id);
        List<Datos.Mood> moods = new ArrayList<>();
        for (Datos.Mood m : Datos.moods(c)) if (elegidos.contains(m.nombre)) moods.add(m);

        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget);
        v.removeAllViews(R.id.filas);
        v.setViewVisibility(R.id.vacio, moods.isEmpty() ? View.VISIBLE : View.GONE);
        Intent elegir = new Intent(c, ElegirMoods.class).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id)
                .setData(Uri.parse("hilights://elegir/" + id));
        v.setOnClickPendingIntent(R.id.vacio, PendingIntent.getActivity(c, 0, elegir,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));

        // Tamaño con el celular parado, sin los bordes. Si el escritorio no lo dice, el de fábrica (4x1)
        Bundle o = w.getAppWidgetOptions(id);
        int ancho = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 0);
        int alto = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 0);
        ancho = (ancho > 0 ? ancho : 320) - 12;
        alto = (alto > 0 ? alto : 80) - 12;
        int columnas = columnas(moods.size(), ancho, alto);
        int filas = (moods.size() + columnas - 1) / columnas;
        int celdaAncho = ancho / columnas, celdaAlto = alto / Math.max(1, filas);
        boolean nombres = conNombres(celdaAncho, celdaAlto);
        int circulo = Math.max(20, Math.min(76, circulo(celdaAncho, celdaAlto)));
        String[] estado = Datos.estado(c);
        for (int f = 0; f < filas; f++) {
            RemoteViews fila = new RemoteViews(c.getPackageName(), R.layout.widget_fila);
            for (int i = f * columnas; i < (f + 1) * columnas; i++) {
                if (i < moods.size()) {
                    fila.addView(R.id.fila, boton(c, moods.get(i), estado, circulo, nombres));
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

    private static RemoteViews boton(Context c, Datos.Mood m, String[] estado, int circulo, boolean nombres) {
        RemoteViews b = new RemoteViews(c.getPackageName(), R.layout.widget_mood);
        b.setImageViewBitmap(R.id.circulo, Dibujo.circulo(c, m.colores, circulo));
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
            if (mood != null) AplicarMood.pedir(c, mood);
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
