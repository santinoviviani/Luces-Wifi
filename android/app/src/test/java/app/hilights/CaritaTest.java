package app.hilights;

import static org.junit.Assert.*;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.Drawable;
import android.os.Looper;
import android.view.View;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;

import java.io.File;
import java.io.FileOutputStream;
import java.time.Duration;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34, qualifiers = "w400dp-h800dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class CaritaTest {
    private final Context c = RuntimeEnvironment.getApplication();

    private void guardar(Bitmap b, String nombre) throws Exception {
        new File("build/fotos").mkdirs();
        try (FileOutputStream f = new FileOutputStream("build/fotos/" + nombre + ".png")) {
            b.compress(Bitmap.CompressFormat.PNG, 100, f);
        }
    }

    @Test
    public void guinaSeAgrandaYSeVa() throws Exception {
        Carita v = new Carita(c);
        v.measure(View.MeasureSpec.makeMeasureSpec(800, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(1600, View.MeasureSpec.EXACTLY));
        v.layout(0, 0, 800, 1600);
        Bitmap tira = Bitmap.createBitmap(3200, 1600, Bitmap.Config.ARGB_8888);
        Canvas l = new Canvas(tira);
        int[] tiempos = {0, 330, 620, 800};
        for (int i = 0; i < 4; i++) {
            v.momento(tiempos[i]);
            l.save();
            l.translate(800 * i, 0);
            l.clipRect(0, 0, 800, 1600);
            l.drawColor(0xFF33506B);
            v.draw(l);
            l.restore();
        }
        guardar(tira, "inicio");
        // Al final no queda nada tapando la app
        v.momento(9999);
        Bitmap fin = Bitmap.createBitmap(800, 1600, Bitmap.Config.ARGB_8888);
        v.draw(new Canvas(fin));
        for (int[] p : new int[][]{{0, 0}, {799, 1599}, {400, 800}, {400, 700}, {5, 800}}) assertEquals(0, fin.getPixel(p[0], p[1]));
    }

    @Test
    public void avisaUnaSolaVez() {
        Carita v = new Carita(c);
        int[] veces = {0};
        v.irse(() -> veces[0]++);
        v.irse(() -> veces[0]++);  // la página puede avisar dos veces que cargó
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(2));
        assertEquals(1, veces[0]);
    }

    /** La del sistema (Android 12 en adelante) y la de la app: el mismo dibujo, en el mismo lugar. */
    @Test
    public void noSeNotaElSaltoDesdeLaDelSistema() throws Exception {
        Bitmap sistema = Bitmap.createBitmap(800, 1600, Bitmap.Config.ARGB_8888);
        Canvas l = new Canvas(sistema);
        l.drawColor(c.getColor(R.color.fondo));
        Drawable d = c.getDrawable(R.drawable.lamparita_abierta);
        d.setBounds(400 - 288, 800 - 288, 400 + 288, 800 + 288);
        d.draw(l);
        Carita v = new Carita(c);
        v.layout(0, 0, 800, 1600);
        Bitmap app = Bitmap.createBitmap(800, 1600, Bitmap.Config.ARGB_8888);
        v.draw(new Canvas(app));
        int distintos = 0;
        for (int y = 400; y < 1200; y += 2)
            for (int x = 100; x < 700; x += 2) {
                int a = sistema.getPixel(x, y), b = app.getPixel(x, y);
                if (Math.abs((a & 255) - (b & 255)) > 60) distintos++;
            }
        guardar(sistema, "inicio_sistema");
        assertTrue("puntos distintos: " + distintos, distintos < 150);
    }
}
