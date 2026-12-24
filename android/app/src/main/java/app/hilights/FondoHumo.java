package app.hilights;

import android.animation.ValueAnimator;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.PixelFormat;
import android.graphics.drawable.Drawable;
import android.os.SystemClock;

/** El fondo de la barra de moods: el humo sale del círculo que se tocó, la llena y se sigue moviendo despacio. */
class FondoHumo extends Drawable {
    private final float punta;
    private int[] colores = {};
    private float cx, cy;
    private long empezo;
    private Bitmap antes, ultimo;

    FondoHumo(float punta) {
        this.punta = punta;
    }

    /** Desde el punto (x, y) del rectángulo. Uno nuevo avanza sobre lo que se estaba viendo. */
    void salir(int[] colores, float x, float y) {
        this.colores = colores;
        cx = x / Math.max(1, getBounds().width());
        cy = y / Math.max(1, getBounds().height());
        antes = ultimo;
        empezo = SystemClock.uptimeMillis();
        invalidateSelf();
    }

    @Override
    public void draw(Canvas l) {
        int w = getBounds().width(), h = getBounds().height();
        if (empezo == 0 || w <= 0 || h <= 0) return;
        long ahora = SystemClock.uptimeMillis();
        int[] t = Humo.tamano(w, h);
        if (antes != null && (antes.getWidth() != t[0] || antes.getHeight() != t[1])) antes = null;  // cambió el alto
        boolean animado = ValueAnimator.areAnimatorsEnabled();
        ultimo = Humo.cuadro(t[0], t[1], colores, animado ? ahora % 3600000 * .00006f : 0, cx, cy,
                animado ? (int) (ahora - empezo) : Humo.QUIETO, antes, 0);
        Humo.estirar(l, ultimo, w, h, punta);
        if (animado) scheduleSelf(this::invalidateSelf, ahora + 33);
    }

    @Override
    public void setAlpha(int a) {}

    @Override
    public void setColorFilter(ColorFilter f) {}

    @Override
    @SuppressWarnings("deprecation")
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }
}
