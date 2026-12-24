package app.hilights;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.graphics.SweepGradient;

/** El círculo de un mood, como en la app: un color con brillo, o todos sus colores en ronda. */
final class Dibujo {
    private Dibujo() {}

    /** @param aro con un borde blanco: el mood puesto, para que no se confunda con el humo */
    static Bitmap circulo(Context c, int[] colores, int dp, boolean aro) {
        int t = Math.round(dp * c.getResources().getDisplayMetrics().density);
        float r = t / 2f;
        Bitmap b = Bitmap.createBitmap(t, t, Bitmap.Config.ARGB_8888);
        Canvas lienzo = new Canvas(b);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        if (colores.length < 2) {
            int color = colores.length == 0 ? 0xFF4A4A4F : colores[0];
            p.setShader(new RadialGradient(t * .35f, t * .3f, t * .75f, aclarar(color), color, Shader.TileMode.CLAMP));
        } else {
            int[] ronda = java.util.Arrays.copyOf(colores, colores.length + 1);
            ronda[colores.length] = colores[0];
            lienzo.rotate(120, r, r);  // conic-gradient(from 210deg) de la app: acá el cero está a la derecha
            p.setShader(new SweepGradient(r, r, ronda, null));
        }
        float borde = aro ? r * .16f : 1;
        lienzo.drawCircle(r, r, r - borde, p);
        if (aro) {
            p.setShader(null);
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeWidth(r * .075f);
            p.setColor(0xFFFFFFFF);
            lienzo.drawCircle(r, r, r - r * .045f, p);
        }
        return b;
    }

    private static int aclarar(int color) {
        int s = 0xFF;
        for (int d = 16; d >= 0; d -= 8) {
            int x = (color >> d) & 0xFF;
            s = (s << 8) | Math.round(x + (255 - x) * .45f);
        }
        return s;
    }
}
