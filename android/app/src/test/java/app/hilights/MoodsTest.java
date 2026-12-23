package app.hilights;

import static org.junit.Assert.*;

import android.app.job.JobScheduler;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Bundle;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadows.ShadowAppWidgetManager;

import java.io.File;
import java.io.FileOutputStream;
import java.util.Arrays;
import java.util.List;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34, qualifiers = "w400dp-h800dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class MoodsTest {
    private Context c;
    private AppWidgetManager w;
    private ShadowAppWidgetManager sombra;

    private static String json(String... nombres) {
        StringBuilder s = new StringBuilder("[");
        String[] colores = {"16726281,4868687", "14676223", "65280", "11176959,255,16711680"};
        for (int i = 0; i < nombres.length; i++) {
            s.append(i > 0 ? "," : "").append("{\"nombre\":\"").append(nombres[i]).append("\",\"colores\":[")
                    .append(colores[i % 4]).append("]}");
        }
        return s.append("]").toString();
    }

    private int widget(int alto, String... elegidos) {
        return widget(342, alto, elegidos);
    }

    private int widget(int ancho, int alto, String... elegidos) {
        int id = sombra.createWidget(WidgetMoods.class, R.layout.widget);
        Bundle o = new Bundle();
        o.putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, ancho);
        o.putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, alto);
        w.updateAppWidgetOptions(id, o);
        Datos.elegir(c, id, Arrays.asList(elegidos));
        WidgetMoods.dibujar(c, w, id);
        return id;
    }

    private void foto(View v, int ancho, int alto, String nombre) throws Exception {
        float d = c.getResources().getDisplayMetrics().density;
        v.measure(View.MeasureSpec.makeMeasureSpec((int) (ancho * d), View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec((int) (Math.abs(alto) * d), alto > 0 ? View.MeasureSpec.EXACTLY : View.MeasureSpec.AT_MOST));
        v.layout(0, 0, v.getMeasuredWidth(), v.getMeasuredHeight());
        Bitmap b = Bitmap.createBitmap(v.getWidth(), v.getHeight(), Bitmap.Config.ARGB_8888);
        Canvas lienzo = new Canvas(b);
        lienzo.drawColor(0xFF33506B);
        v.draw(lienzo);
        File carpeta = new File("build/fotos");
        carpeta.mkdirs();
        try (FileOutputStream f = new FileOutputStream(new File(carpeta, nombre + ".png"))) {
            b.compress(Bitmap.CompressFormat.PNG, 100, f);
        }
    }

    @Before
    public void preparar() {
        c = RuntimeEnvironment.getApplication();
        w = AppWidgetManager.getInstance(c);
        sombra = Shadows.shadowOf(w);
        Datos.guardarMoods(c, json("Noche", "Lectura", "Cine", "Fiesta", "Mañana", "Siesta"));
    }

    @Test
    public void elWidgetMuestraSoloLosElegidos() throws Exception {
        View v = sombra.getViewFor(widget(80, "Noche", "Cine", "Fiesta"));
        LinearLayout filas = v.findViewById(R.id.filas);
        assertEquals(1, filas.getChildCount());
        LinearLayout fila = (LinearLayout) filas.getChildAt(0);
        assertEquals(3, fila.getChildCount());
        assertEquals("Cine", ((TextView) fila.getChildAt(1).findViewById(R.id.nombre)).getText().toString());
        assertEquals(View.GONE, v.findViewById(R.id.vacio).getVisibility());
        foto(v, 330, 72, "widget_1_fila");
    }

    @Test
    public void seisVanEnDosFilasSiHayAlto() throws Exception {
        String[] seis = {"Noche", "Lectura", "Cine", "Fiesta", "Mañana", "Siesta"};
        View v = sombra.getViewFor(widget(180, seis));
        assertEquals(2, ((LinearLayout) v.findViewById(R.id.filas)).getChildCount());
        foto(v, 330, 170, "widget_2_filas");
        assertEquals(1, ((LinearLayout) sombra.getViewFor(widget(80, seis)).findViewById(R.id.filas)).getChildCount());
    }

    /** Dibuja, saca la foto y devuelve «filas x columnas». */
    private String grilla(int ancho, int alto, int cuantos) throws Exception {
        String[] todos = {"Noche", "Lectura", "Cine", "Fiesta", "Mañana", "Siesta", "Cena", "Juegos"};
        Datos.guardarMoods(c, json(todos));
        View v = sombra.getViewFor(widget(ancho, alto, Arrays.copyOf(todos, cuantos)));
        foto(v, ancho, alto, "widget_" + cuantos + "_en_" + ancho + "x" + alto);
        LinearLayout filas = v.findViewById(R.id.filas);
        int llenos = 0;
        for (int f = 0; f < filas.getChildCount(); f++) {
            LinearLayout fila = (LinearLayout) filas.getChildAt(f);
            for (int i = 0; i < fila.getChildCount(); i++) {
                View m = fila.getChildAt(i);
                if (m.getVisibility() != View.VISIBLE) continue;
                llenos++;
                // el círculo y el nombre entran enteros en su lugar
                View circulo = m.findViewById(R.id.circulo), nombre = m.findViewById(R.id.nombre);
                assertTrue(circulo.getTop() >= 0 && circulo.getLeft() >= 0 && circulo.getRight() <= m.getWidth());
                assertTrue((nombre.getVisibility() == View.VISIBLE ? nombre : circulo).getBottom() <= m.getHeight());
            }
        }
        assertEquals(cuantos, llenos);
        return filas.getChildCount() + "x" + ((LinearLayout) filas.getChildAt(0)).getChildCount();
    }

    @Test
    public void elWidgetSeAcomodaAlTamano() throws Exception {
        assertEquals("2x2", grilla(170, 180, 4));
        assertEquals("2x2", grilla(170, 180, 3));
        assertEquals("1x4", grilla(342, 80, 4));
        assertEquals("4x1", grilla(80, 380, 4));
        assertEquals("2x4", grilla(342, 180, 8));
        assertEquals("4x2", grilla(170, 380, 8));
        assertEquals("1x2", grilla(170, 80, 2));
        assertEquals("2x2", grilla(80, 80, 4));
        assertEquals("1x1", grilla(170, 180, 1));
    }

    @Test
    public void alCambiarElTamanoSeReacomoda() {
        int id = widget(342, 80, "Noche", "Lectura", "Cine", "Fiesta");
        Bundle o = new Bundle();
        o.putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 170);
        o.putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 180);
        w.updateAppWidgetOptions(id, o);
        new WidgetMoods().onAppWidgetOptionsChanged(c, w, id, o);
        assertEquals(2, ((LinearLayout) sombra.getViewFor(id).findViewById(R.id.filas)).getChildCount());
    }

    @Test
    public void tocarUnMoodLoPideYLoAvisa() {
        int id = widget(80, "Noche", "Cine");
        new WidgetMoods().onReceive(c, new Intent("app.hilights.APLICAR").putExtra("mood", "Cine"));
        assertEquals("Cine", c.getSystemService(JobScheduler.class).getAllPendingJobs().get(0).getExtras().getString("mood"));
        LinearLayout fila = (LinearLayout) ((LinearLayout) sombra.getViewFor(id).findViewById(R.id.filas)).getChildAt(0);
        assertEquals("Noche", ((TextView) fila.getChildAt(0).findViewById(R.id.nombre)).getText().toString());
        assertEquals("Aplicando…", ((TextView) fila.getChildAt(1).findViewById(R.id.nombre)).getText().toString());
    }

    @Test
    public void unMoodRenombradoSigueYUnoBorradoSeVa() {
        int id = widget(80, "Noche", "Cine");
        Datos.guardarMoods(c, json("Noche", "Lectura", "Película", "Fiesta", "Mañana", "Siesta"));
        assertEquals(Arrays.asList("Noche", "Película"), Datos.elegidos(c, id));
        Datos.guardarMoods(c, json("Lectura", "Película"));
        WidgetMoods.dibujar(c, w, id);
        LinearLayout filas = sombra.getViewFor(id).findViewById(R.id.filas);
        assertEquals(1, ((LinearLayout) filas.getChildAt(0)).getChildCount());
        Datos.guardarMoods(c, "[]");
        WidgetMoods.dibujar(c, w, id);
        assertEquals(View.VISIBLE, sombra.getViewFor(id).findViewById(R.id.vacio).getVisibility());
    }

    @Test
    public void elBotonRecuerdaLosElegidos() {
        Datos.elegirBoton(c, List.of("Noche", "Cine"));
        Datos.guardarMoods(c, json("Noche", "Lectura", "Película", "Fiesta", "Mañana", "Siesta"));
        assertEquals(List.of("Noche", "Película"), Datos.boton(c));
        Datos.elegirBoton(c, Datos.nombres(Datos.moods(c)));
        assertTrue(Datos.boton(c).isEmpty());  // todos: los nuevos aparecen solos
        Datos.archivo(c).edit().putString("botones", "[\"Noche\",\"\",\"Siesta\",\"\"]").commit();
        assertEquals(List.of("Noche", "Siesta"), Datos.boton(c));
    }

    @Test
    public void loApagadoSoloEstaVezDespiertaLaApp() {
        org.robolectric.shadows.ShadowAlarmManager.setCanScheduleExactAlarms(true);
        org.robolectric.shadows.ShadowAlarmManager reloj = Shadows.shadowOf(c.getSystemService(android.app.AlarmManager.class));
        JobScheduler agenda = c.getSystemService(JobScheduler.class);
        long antes = System.currentTimeMillis();
        Volver.programar(c, 3600);
        assertEquals(1, reloj.getScheduledAlarms().size());
        long hora = reloj.peekNextScheduledAlarm().triggerAtTime;
        assertTrue(hora >= antes + 3600_000 && hora < antes + 3660_000);
        Volver.programar(c, 7200);  // uno nuevo reemplaza al anterior
        assertEquals(1, reloj.getScheduledAlarms().size());
        hora = reloj.peekNextScheduledAlarm().triggerAtTime;
        // Reinicio del celular: los avisos se pierden y se reponen a la misma hora, sin correr nada
        reloj.getScheduledAlarms().clear();
        new Despertador().onReceive(c, new Intent(Intent.ACTION_BOOT_COMPLETED));
        assertEquals(hora, reloj.peekNextScheduledAlarm().triggerAtTime);
        assertNull(agenda.getPendingJob(Volver.TAREA));
        // Llega la hora: corre con conexión, y queda un reintento por si se corta
        new Despertador().onReceive(c, new Intent(c, Despertador.class));
        assertNotNull(agenda.getPendingJob(Volver.TAREA));
        assertEquals(android.app.job.JobInfo.NETWORK_TYPE_ANY, agenda.getPendingJob(Volver.TAREA).getNetworkType());
        assertEquals(1, reloj.getScheduledAlarms().size());
        Volver.programar(c, -1);
        assertEquals(0, reloj.getScheduledAlarms().size());
        new Despertador().onReceive(c, new Intent(Intent.ACTION_BOOT_COMPLETED));
        assertEquals(0, reloj.getScheduledAlarms().size());
    }

    @Test
    public void elBotonDelQrPreguntaAntesDeTraer() throws Exception {
        // Así lo abre el navegador al tocar «Traer mis luces»
        Intent i = Intent.parseUri("intent://traer?de=http%3A%2F%2F192.0.2.7%3A8768%2Fabcdefgh_123&clave=ab-_9#Intent;scheme=hilights;package="
                + c.getPackageName() + ";end", Intent.URI_INTENT_SCHEME).addCategory(Intent.CATEGORY_BROWSABLE);
        assertEquals("http://192.0.2.7:8768/abcdefgh_123", i.getData().getQueryParameter("de"));
        assertEquals("ab-_9", i.getData().getQueryParameter("clave"));
        assertEquals(TraerLuces.class.getName(), c.getPackageManager().resolveActivity(i, 0).activityInfo.name);
        TraerLuces t = Robolectric.buildActivity(TraerLuces.class, i).setup().get();
        Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        assertTrue(t.cuadro.isShowing());
        assertFalse(t.isFinishing());
        t.cuadro.getButton(android.app.AlertDialog.BUTTON_NEGATIVE).performClick();
        Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        assertTrue(t.isFinishing());
        // Sin datos no pregunta nada
        assertTrue(Robolectric.buildActivity(TraerLuces.class, new Intent()).create().get().isFinishing());
    }

    @Test
    public void mantenerApretadoElBotonAbreLaEleccion() throws Exception {
        // Así lo busca Android al mantener apretado un botón de la barra
        Intent i = new Intent("android.service.quicksettings.action.QS_TILE_PREFERENCES").setPackage(c.getPackageName());
        android.content.pm.ActivityInfo a = c.getPackageManager().resolveActivity(i, 0).activityInfo;
        assertEquals(ElegirBoton.class.getName(), a.name);
        assertTrue(a.exported);
        Datos.elegirBoton(c, List.of("Noche", "Lectura"));
        ElegirBoton e = Robolectric.buildActivity(ElegirBoton.class, i).setup().get();
        LinearLayout lista = e.findViewById(R.id.lista);
        for (int n = 0; n < 200 && lista.getChildCount() == 0; n++) {
            Thread.sleep(50);
            Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        }
        assertTrue(((android.widget.CheckBox) lista.getChildAt(0)).isChecked());
        assertFalse(((android.widget.CheckBox) lista.getChildAt(2)).isChecked());
        lista.getChildAt(0).performClick();
        lista.getChildAt(2).performClick();
        e.findViewById(R.id.guardar).performClick();
        assertEquals(List.of("Lectura", "Cine"), Datos.boton(c));
        assertTrue(e.isFinishing());
    }

    @Test
    public void elBotonSeOfreceUnaSolaVez() {
        android.app.Activity a = Robolectric.buildActivity(android.app.Activity.class).setup().get();
        BotonFranja.respuesta(a, 1000);  // no se pudo preguntar: queda para la próxima
        assertFalse(Datos.archivo(c).getBoolean("boton_ofrecido", false));
        BotonFranja.respuesta(a, 2);
        assertTrue(Datos.archivo(c).getBoolean("boton_ofrecido", false));
    }

    @Test
    public void laFranjaMuestraLosElegidosYAplica() throws Exception {
        assertEquals(6, ((LinearLayout) Robolectric.buildActivity(Franja.class).setup().get().findViewById(R.id.lista)).getChildCount());
        Datos.elegirBoton(c, List.of("Noche", "Lectura", "Fiesta"));
        Franja a = Robolectric.buildActivity(Franja.class).setup().get();
        LinearLayout lista = a.findViewById(R.id.lista);
        assertEquals(3, lista.getChildCount());
        TextView aviso = a.findViewById(R.id.aviso);
        foto(((android.view.ViewGroup) a.findViewById(android.R.id.content)).getChildAt(0), 380, -600, "franja");
        lista.getChildAt(1).performClick();
        assertEquals("Aplicando Lectura…", aviso.getText().toString());
        assertEquals("Lectura", c.getSystemService(JobScheduler.class).getAllPendingJobs().get(0).getExtras().getString("mood"));
        Datos.estado(c, Datos.FALLO, "Lectura", "Falló: Balcón (no responde)");
        Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        assertEquals("Falló: Balcón (no responde)", aviso.getText().toString());
        Datos.estado(c, Datos.LISTO, "Lectura", "");
        Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(1));
        assertTrue(a.isFinishing());
    }

    @Test
    public void elegirGuardaLosMarcados() throws Exception {
        int id = sombra.createWidget(WidgetMoods.class, R.layout.widget);
        android.appwidget.AppWidgetProviderInfo info = new android.appwidget.AppWidgetProviderInfo();
        info.provider = new ComponentName(c, WidgetMoods.class);
        sombra.addBoundWidget(id, info);
        // Acá Python no existe: usa la copia de los moods que ya había
        ElegirMoods a = Robolectric.buildActivity(ElegirMoods.class,
                new Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id)).setup().get();
        LinearLayout lista = a.findViewById(R.id.lista);
        for (int i = 0; i < 200 && lista.getChildCount() == 0; i++) {
            Thread.sleep(50);
            Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        }
        assertEquals(6, lista.getChildCount());
        foto(((android.view.ViewGroup) a.findViewById(android.R.id.content)).getChildAt(0), 344, -600, "elegir");
        lista.getChildAt(0).performClick();
        lista.getChildAt(4).performClick();
        a.findViewById(R.id.guardar).performClick();
        assertEquals(List.of("Lectura", "Cine", "Fiesta", "Mañana"), Datos.elegidos(c, id));
        assertTrue(a.isFinishing());
        assertEquals(android.app.Activity.RESULT_OK, Shadows.shadowOf(a).getResultCode());
    }

    @Test
    public void unWidgetPuestoSePuedeCambiar() throws Exception {
        int id = widget(80, "Cine", "Fiesta");
        android.appwidget.AppWidgetProviderInfo info = new android.appwidget.AppWidgetProviderInfo();
        info.provider = new ComponentName(c, WidgetMoods.class);
        sombra.addBoundWidget(id, info);
        ElegirMoods a = Robolectric.buildActivity(ElegirMoods.class,
                new Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id)).setup().get();
        LinearLayout lista = a.findViewById(R.id.lista);
        for (int i = 0; i < 200 && lista.getChildCount() == 0; i++) {
            Thread.sleep(50);
            Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        }
        assertFalse(((android.widget.CheckBox) lista.getChildAt(0)).isChecked());
        assertTrue(((android.widget.CheckBox) lista.getChildAt(2)).isChecked());
        lista.getChildAt(0).performClick();
        lista.getChildAt(2).performClick();
        a.findViewById(R.id.guardar).performClick();
        LinearLayout fila = (LinearLayout) ((LinearLayout) sombra.getViewFor(id).findViewById(R.id.filas)).getChildAt(0);
        assertEquals("Noche", ((TextView) fila.getChildAt(0).findViewById(R.id.nombre)).getText().toString());
        assertEquals("Fiesta", ((TextView) fila.getChildAt(1).findViewById(R.id.nombre)).getText().toString());
    }
}
