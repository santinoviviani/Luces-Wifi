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
        assertEquals("Lectura", c.getSystemService(JobScheduler.class).getAllPendingJobs().get(0).getExtras().getString("mood"));
        assertEquals("Moods", aviso.getText().toString());
        // Tarda siempre lo mismo, sin esperar a las luces; otro toque arranca de nuevo
        org.robolectric.shadows.ShadowLooper reloj = Shadows.shadowOf(android.os.Looper.getMainLooper());
        reloj.idleFor(java.time.Duration.ofMillis(1000));
        lista.getChildAt(0).performClick();
        reloj.idleFor(java.time.Duration.ofMillis(Humo.DURA - 100));
        assertFalse(a.isFinishing());
        reloj.idleFor(java.time.Duration.ofMillis(100));
        assertTrue(a.isFinishing());
        assertEquals(Datos.APLICANDO, Datos.estado(c)[0]);
        assertEquals("Noche", c.getSystemService(JobScheduler.class).getAllPendingJobs().get(0).getExtras().getString("mood"));
    }

    @Test
    public void siFallaLoAvisanElBotonYLaBarraAlAbrirla() {
        BotonFranja b = Robolectric.buildService(BotonFranja.class).create().get();
        b.onStartListening();
        assertNull(b.getQsTile().getSubtitle());
        AplicarMood.fallo(c, "Lectura", "Falló: Balcón (no responde)");
        b.onStartListening();
        assertEquals("Falló el último", b.getQsTile().getSubtitle().toString());
        Franja a = Robolectric.buildActivity(Franja.class).setup().get();
        TextView aviso = a.findViewById(R.id.aviso);
        assertEquals("Lectura falló: Balcón (no responde)", aviso.getText().toString());
        ((LinearLayout) a.findViewById(R.id.lista)).getChildAt(0).performClick();
        assertEquals(View.INVISIBLE, aviso.getVisibility());
        b.onStartListening();
        assertNull(b.getQsTile().getSubtitle());  // ya se vio
        AplicarMood.fallo(c, "Lectura", "No se pudo aplicar");
        AplicarMood.pedir(c, "Cine");
        assertEquals("", Datos.falla(c));  // un pedido nuevo la borra
    }

    @Test
    public void laFranjaApareceDondeSeElige() throws Exception {
        android.view.WindowManager.LayoutParams p = Robolectric.buildActivity(Franja.class).setup().get().getWindow().getAttributes();
        assertEquals(android.view.Gravity.BOTTOM, p.gravity);  // sin elegir: abajo, como siempre
        // Se elige manteniendo apretado el botón
        ElegirBoton e = Robolectric.buildActivity(ElegirBoton.class).setup().get();
        LinearLayout lista = e.findViewById(R.id.lista);
        for (int n = 0; n < 200 && lista.getChildCount() == 0; n++) {
            Thread.sleep(50);
            Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
        }
        assertTrue(((android.widget.RadioButton) e.findViewById(R.id.abajo)).isChecked());
        e.findViewById(R.id.izquierda).performClick();
        assertFalse(((android.widget.RadioButton) e.findViewById(R.id.abajo)).isChecked());
        foto(((android.view.ViewGroup) e.findViewById(android.R.id.content)).getChildAt(0), 344, -700, "elegir_boton");
        e.findViewById(R.id.guardar).performClick();
        assertEquals(Datos.IZQUIERDA, Datos.lado(c));

        int[] bordes = {android.view.Gravity.TOP, android.view.Gravity.LEFT | android.view.Gravity.CENTER_VERTICAL,
                android.view.Gravity.RIGHT | android.view.Gravity.CENTER_VERTICAL};
        String[] lados = {Datos.ARRIBA, Datos.IZQUIERDA, Datos.DERECHA};
        for (int i = 0; i < 3; i++) {
            Datos.elegirLado(c, lados[i]);
            Franja a = Robolectric.buildActivity(Franja.class).setup().get();
            p = a.getWindow().getAttributes();
            assertEquals(bordes[i], p.gravity);
            assertEquals(6, ((LinearLayout) a.findViewById(R.id.lista)).getChildCount());
            assertEquals(i == 0, p.width == android.view.ViewGroup.LayoutParams.MATCH_PARENT);
            View v = ((android.view.ViewGroup) a.findViewById(android.R.id.content)).getChildAt(0);
            if (i == 1) foto(v, 108, -400, "franja_columna");  // no entran todos: se desliza
        }
    }

    private static int transparentes(Bitmap b) {
        int n = 0;
        for (int y = 0; y < b.getHeight(); y++) for (int x = 0; x < b.getWidth(); x++) if (b.getPixel(x, y) >>> 24 < 250) n++;
        return n;
    }

    @Test
    public void elHumoSaleDelCirculoYLlenaTodo() {
        int[] colores = {0xFFFF5A0A, 0xFFFF1E5A};
        int[] t = Humo.tamano(360, 120);
        int todo = t[0] * t[1], anterior = todo + 1;
        for (int ms : new int[]{0, 400, 750, 1100, Humo.DURA}) {
            int faltan = transparentes(Humo.cuadro(t[0], t[1], colores, 0, .15f, .5f, ms, null, 0));
            assertTrue(ms + ": " + faltan, faltan < anterior);
            anterior = faltan;
        }
        assertEquals(0, anterior);
        Bitmap b = Humo.cuadro(t[0], t[1], colores, 0, .15f, .5f, 400, null, 0);
        assertTrue(b.getPixel((int) (t[0] * .15f), t[1] / 2) >>> 24 > 200);  // ya salió del círculo
        assertEquals(0, b.getPixel(t[0] - 1, t[1] / 2) >>> 24);  // y del otro lado todavía no llegó
        assertEquals(0, Humo.colores(new int[]{0xFF4A4A4F}).length);  // todo apagado: sin humo
    }

    @Test
    public void elWidgetQuedaConElHumoQuietoYSiFallaSeVa() throws Exception {
        int id = widget(80, "Noche", "Cine", "Fiesta");
        android.widget.ImageView humo = sombra.getViewFor(id).findViewById(R.id.humo);
        assertTrue(humo.getDrawable() == null || ((android.graphics.drawable.BitmapDrawable) humo.getDrawable()).getBitmap() == null);
        WidgetMoods.humo(c, Humo.colores(Datos.moods(c).get(3).colores), "Fiesta");
        WidgetMoods.dibujarTodos(c);
        View v = sombra.getViewFor(id);
        Bitmap uno = ((android.graphics.drawable.BitmapDrawable) ((android.widget.ImageView) v.findViewById(R.id.humo)).getDrawable()).getBitmap();
        foto(v, 342, 80, "widget_humo");
        WidgetMoods.dibujarTodos(c);
        Bitmap dos = ((android.graphics.drawable.BitmapDrawable) ((android.widget.ImageView) sombra.getViewFor(id).findViewById(R.id.humo)).getDrawable()).getBitmap();
        assertTrue(uno.sameAs(dos));  // quieto
        assertEquals("Fiesta", Datos.moodDelHumo(c));
        WidgetMoods.humo(c, new int[0], "");
        assertEquals(0, Datos.humo(c).length);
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
