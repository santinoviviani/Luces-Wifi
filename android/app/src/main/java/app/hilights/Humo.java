package app.hilights;

import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Shader;

/**
 * El humo con los colores de un mood, para la barra y el widget. Es la misma cuenta que HUMO en web/app.js,
 * hecha en un dibujo chiquito que después se estira.
 */
final class Humo {
    static final int DURA = 1500;  // lo que tarda en llenar el rectángulo, en milisegundos
    static final int TOTAL = DURA * 13 / 10;  // y hasta que los colores bajan a los del fondo
    static final float MATE = 1;  // qué tan mate queda el del widget: 0 nada, 1 del todo
    static final int QUIETO = Integer.MAX_VALUE;
    private static final int APAGADA = 0xFF4A4A4F;

    private Humo() {}

    /** Los colores del círculo del mood; con todas las luces apagadas no hay humo. */
    static int[] colores(int[] delCirculo) {
        for (int c : delCirculo) if (c != APAGADA) return delCirculo;
        return new int[0];
    }

    /** El tamaño del dibujo chico para un rectángulo de esa forma. */
    static int[] tamano(float ancho, float alto) {
        float e = Math.min(44 / Math.min(ancho, alto), 150 / Math.max(ancho, alto));
        return new int[]{Math.max(2, Math.round(ancho * e)), Math.max(2, Math.round(alto * e))};
    }

    /**
     * El humo a los tantos milisegundos de salir de (cx, cy), que van de 0 a 1.
     *
     * @param tiempo cuánto se movió; siempre igual: queda quieto
     * @param antes  lo que se ve donde todavía no llegó (mismo tamaño), o null si nada
     * @param mate   qué tan apagado y parejo termina, de 0 a 1; mientras sale va con sus colores
     */
    static Bitmap cuadro(int w, int h, int[] colores, float tiempo, float cx, float cy, int ms, Bitmap antes, float mate) {
        float k = Math.min(1, (float) ms / DURA), menor = Math.min(w, h);
        float avance = k < .5f ? 2 * k * k : 1 - 2 * (1 - k) * (1 - k);
        float vivo = .8f * (1 - limitar(((float) ms / DURA - .4f) / .9f));
        float apagar = mate * (1 - vivo / .8f);
        int n = colores.length;
        float[][] cs = new float[n][];
        float[] todos = new float[3];
        for (int i = 0; i < n; i++) {
            cs[i] = paraFondo(colores[i], vivo);
            for (int j = 0; j < 3; j++) todos[j] += cs[i][j] / n;
        }
        float ox = cx * w, oy = cy * h, r0 = .1f;
        float r1 = (float) Math.hypot(Math.max(ox, w - ox), Math.max(oy, h - oy)) / menor + .5f;
        float radio = r0 + (r1 - r0) * avance, borde = Math.min(.16f, radio * .35f);
        int[] viejo = null, sale = new int[w * h];
        if (antes != null) antes.getPixels(viejo = new int[w * h], 0, w, 0, 0, w, h);
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                float px = (x + .5f - w / 2f) / menor, py = (h / 2f - y - .5f) / menor;
                float q0 = nube(px * 1.3f, py * 1.3f + tiempo, 2), q1 = nube(px * 1.3f + 5.2f, py * 1.3f + 1.3f - tiempo, 2);
                float ax = px * 1.3f + 2.6f * q0, ay = py * 1.3f + 2.6f * q1;
                float r = nube(ax + 1.7f + .8f * tiempo, ay + 9.2f, 2), s = nube(ax + 8.3f, ay + 2.8f - .7f * tiempo, 2);
                float humo = nube(px * 1.2f + 2.8f * r, py * 1.2f + 2.8f * s, 3);
                float llego = 1;
                if (k < 1) {
                    float lejos = (float) Math.hypot(x + .5f - ox, y + .5f - oy) / menor;
                    float onda = (humo - .5f) * Math.min(.75f, radio * 1.1f) + (q0 - .5f) * Math.min(.5f, radio * .7f);
                    llego = escalon(-borde, borde, radio - lejos + onda);
                }
                float[] c = {0, 0, 0};
                if (n > 0) {
                    float dx = px + (q0 - .5f) * .9f + (r - .5f) * .9f, dy = py + (q1 - .5f) * .9f + (s - .5f) * .9f;
                    float u = (float) ((Math.atan2(dx, dy) - 3.665191) / 6.283185);
                    u -= (float) Math.floor(u);
                    float peso = 0;
                    for (int i = 0; i < n; i++) {
                        float l = Math.abs(u - (float) i / n), p = escalon(0, 1, 1 - Math.min(l, 1 - l) * n);
                        for (int j = 0; j < 3; j++) c[j] += cs[i][j] * p;
                        peso += p;
                    }
                    float centro = escalon(0, .3f, (float) Math.hypot(dx, dy));
                    float luz = (.45f + .8f * escalon(.25f, .7f, humo)) * (1 + .35f * escalon(.55f, .8f, r));
                    for (int j = 0; j < 3; j++) c[j] = (todos[j] + (c[j] / Math.max(peso, .001f) - todos[j]) * centro) * luz;
                    if (apagar > 0) enMate(c, luz, apagar);
                }
                sale[y * w + x] = mezclar(c, n > 0 ? llego : 0, viejo == null ? 0 : viejo[y * w + x], 1 - llego);
            }
        }
        return Bitmap.createBitmap(sale, w, h, Bitmap.Config.ARGB_8888);
    }

    /** Saca brillo y contraste: menos luces y sombras, y el color más cerca del gris. */
    private static void enMate(float[] c, float luz, float cuanto) {
        float parejo = 1 + (.72f / luz - 1) * .8f * cuanto;
        float gris = (.3f * c[0] + .59f * c[1] + .11f * c[2]) * parejo;
        for (int j = 0; j < 3; j++) c[j] = c[j] * parejo + (gris - c[j] * parejo) * .45f * cuanto + .03f * cuanto;
    }

    /** Estira el dibujo chico a todo el rectángulo, con las puntas redondeadas. */
    static void estirar(Canvas l, Bitmap chico, float ancho, float alto, float punta) {
        BitmapShader s = new BitmapShader(chico, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
        Matrix m = new Matrix();
        m.setScale(ancho / chico.getWidth(), alto / chico.getHeight());
        s.setLocalMatrix(m);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        p.setShader(s);
        l.drawRoundRect(new RectF(0, 0, ancho, alto), punta, punta, p);
    }

    private static int mezclar(float[] nuevo, float a, int viejo, float queda) {
        float b = (viejo >>> 24) / 255f * queda, alfa = a + b;
        if (alfa < .004f) return 0;
        int s = Math.round(Math.min(1, alfa) * 255) << 24;
        for (int j = 0, d = 16; j < 3; j++, d -= 8) {
            float v = (Math.min(1, nuevo[j]) * a + ((viejo >> d) & 0xFF) / 255f * b) / alfa;
            s |= Math.round(limitar(v) * 255) << d;
        }
        return s;
    }

    /** Más oscuro, para que se lean los nombres (como paraFondo en web/app.js); vivo: cuánto del color entero. */
    private static float[] paraFondo(int color, float vivo) {
        float[] c = {((color >> 16) & 0xFF) / 255f, ((color >> 8) & 0xFF) / 255f, (color & 0xFF) / 255f};
        double luz = .2126 * Math.pow(c[0], 2.2) + .7152 * Math.pow(c[1], 2.2) + .0722 * Math.pow(c[2], 2.2);
        float baja = (float) Math.min(.75, Math.pow(.05 / Math.max(luz, .001), 1 / 2.2));
        for (int j = 0; j < 3; j++) c[j] *= baja + (1 - baja) * vivo;
        return c;
    }

    private static float limitar(float x) {
        return Math.max(0, Math.min(1, x));
    }

    private static float escalon(float a, float b, float x) {
        x = limitar((x - a) / (b - a));
        return x * x * (3 - 2 * x);
    }

    private static float azar(int x, int y) {
        int n = x * 374761393 + y * 668265263;
        n = (n ^ (n >>> 13)) * 1274126177;
        return ((n ^ (n >>> 16)) & 0xFFFF) / 65535f;
    }

    private static float ruido(float x, float y) {
        int i = (int) Math.floor(x), j = (int) Math.floor(y);
        float f = x - i, g = y - j;
        f = f * f * f * (f * (f * 6 - 15) + 10);
        g = g * g * g * (g * (g * 6 - 15) + 10);
        float a = azar(i, j), b = azar(i + 1, j), c = azar(i, j + 1), d = azar(i + 1, j + 1);
        float arriba = a + (b - a) * f, abajo = c + (d - c) * f;
        return arriba + (abajo - arriba) * g;
    }

    /** Ruido suave en capas cada vez más finas. En un dibujo tan chico, pocas alcanzan (más se ven dentadas). */
    private static float nube(float x, float y, int capas) {
        float s = 0, a = .5f;
        for (int i = 0; i < capas; i++) {
            s += a * ruido(x, y);
            float nx = 1.6f * x - 1.2f * y + 7.3f;
            y = 1.2f * x + 1.6f * y + 7.3f;
            x = nx;
            a *= .5f;
        }
        return s / (1 - 2 * a);
    }
}
