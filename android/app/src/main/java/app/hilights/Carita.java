package app.hilights;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.view.View;

/**
 * La pantalla de inicio: la lamparita en un círculo, con los dos ojos abiertos. Al terminar guiña, sube el brillo,
 * y el círculo se abre como una burbuja: adentro ya se ve la app.
 */
public class Carita extends View {
    // Tiempos, en milisegundos
    private static final int CERRAR = 110, BRILLAR = 340, IRSE = 600, TOTAL = CERRAR + BRILLAR + IRSE;
    private static final int VIOLETA = 0xFFA98BFF, BRILLANTE = 0xFFE4DAFF;

    private final Paint pincel = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path foco = new Path(), rayas = new Path(), guino = new Path(), boca = new Path(), tapa = new Path();
    private final int fondo;
    private float ojo = 1;  // 1: abierto, 0: guiñado
    private float brillo = 0;  // 0: normal, 1: a pleno
    private float ida = 0;  // 0: quieta, 1: ya se fue
    private ValueAnimator animacion;

    public Carita(Context c) {
        super(c);
        fondo = c.getColor(R.color.fondo);
        setContentDescription("Abriendo Hi-lights");
        // El mismo dibujo que web/logo.svg (140 x 140)
        foco.arcTo(new RectF(24, 11, 116, 103), 52.5f, -285, true);
        foco.quadTo(50, 100, 51, 107);
        foco.lineTo(89, 107);
        foco.quadTo(90, 100, 98, 93.5f);
        foco.close();
        rayas.moveTo(55, 117.5f);
        rayas.lineTo(85, 117.5f);
        rayas.moveTo(61, 128.5f);
        rayas.lineTo(79, 128.5f);
        guino.moveTo(78, 50);
        guino.quadTo(86, 41, 94, 50);
        boca.moveTo(49, 67);
        boca.quadTo(70, 91, 92, 65);
        pincel.setStrokeCap(Paint.Cap.ROUND);
    }

    /** Guiña y se va; al final avisa (una sola vez, también con las animaciones del celular apagadas). */
    public void irse(Runnable alTerminar) {
        if (animacion != null) return;
        animacion = ValueAnimator.ofFloat(0, TOTAL);
        animacion.setInterpolator(null);
        animacion.setDuration(TOTAL);
        animacion.addUpdateListener(a -> momento((float) a.getAnimatedValue()));
        animacion.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator a) {
                alTerminar.run();
            }
        });
        animacion.start();
    }

    /** Cómo se ve a los tantos milisegundos de empezar a irse. */
    void momento(float ms) {
        ojo = Math.max(0, 1 - ms / CERRAR);
        brillo = suave((ms - CERRAR * 0.6f) / (BRILLAR * 0.7f));
        ida = Math.max(0, Math.min(1, (ms - CERRAR - BRILLAR) / IRSE));
        invalidate();
    }

    private static float suave(float x) {
        x = Math.max(0, Math.min(1, x));
        return x * x * (3 - 2 * x);
    }

    private static int mezcla(int a, int b, float k) {
        int s = 0;
        for (int d = 24; d >= 0; d -= 8) {
            int x = (a >> d) & 0xFF, y = (b >> d) & 0xFF;
            s |= Math.round(x + (y - x) * k) << d;
        }
        return s;
    }

    private static int conAlfa(int color, float alfa) {
        return Math.round(255 * Math.max(0, Math.min(1, alfa))) << 24 | color & 0xFFFFFF;
    }

    @Override
    protected void onDraw(Canvas l) {
        // En el centro de la ventana entera y del mismo tamaño que en la pantalla de inicio del sistema
        int[] lugar = new int[2];
        getLocationInWindow(lugar);
        View todo = getRootView();
        float x = todo.getWidth() / 2f - lugar[0], y = todo.getHeight() / 2f - lugar[1];
        float dp = getResources().getDisplayMetrics().density, punto = 288 * dp / 140;

        // El círculo se abre hasta pasar las esquinas; afuera sigue el fondo
        float chico = 46 * punto, grande = (float) Math.hypot(todo.getWidth(), todo.getHeight()) / 2 + 40 * dp;
        float radio = chico + (grande - chico) * ida * ida * (2 - ida);
        pincel.setShader(null);
        pincel.setStyle(Paint.Style.FILL);
        pincel.setColor(fondo);
        tapa.rewind();
        tapa.setFillType(Path.FillType.EVEN_ODD);
        tapa.addRect(0, 0, getWidth(), getHeight(), Path.Direction.CW);
        tapa.addCircle(x, y, radio, Path.Direction.CW);
        l.drawPath(tapa, pincel);
        // Adentro: tapado hasta que se abre; después se va aclarando y aparece la app
        float tapado = 1 - suave(ida / 0.55f);
        pincel.setColor(conAlfa(0x1F1A2E, tapado));
        l.drawCircle(x, y, radio + 1, pincel);
        // El resplandor del foco y, al abrirse, el borde encendido del círculo
        float luz = brillo * (1 - suave(ida / 0.8f));
        if (luz > 0) {
            float halo = chico * (1.25f + 1.2f * ida);
            pincel.setColor(0xFF000000);
            pincel.setShader(new RadialGradient(x, y - 9 * punto, halo, new int[]{conAlfa(0xC9B4FF, luz * .85f), conAlfa(0xA98BFF, luz * .42f), conAlfa(0xA98BFF, 0)},
                    new float[]{0, .5f, 1}, Shader.TileMode.CLAMP));
            l.drawCircle(x, y - 9 * punto, halo, pincel);
            pincel.setShader(null);
        }
        if (ida > 0 && ida < 1) {
            pincel.setStyle(Paint.Style.STROKE);
            pincel.setStrokeWidth(3 * dp);
            pincel.setColor(conAlfa(0xC9B4FF, .7f * (1 - ida)));
            l.drawCircle(x, y, radio, pincel);
        }

        float alfa = 1 - suave(ida / 0.7f);
        if (alfa <= 0) return;
        float lado = punto * 0.62f * (1 + 2.2f * ida * ida + 0.05f * brillo);
        l.save();
        l.translate(x, y);
        l.scale(lado, lado);
        l.translate(-70, -69.39f);
        int capa = l.saveLayerAlpha(0, 0, 140, 140, Math.round(alfa * 255));
        pincel.setStrokeWidth(7);
        pincel.setStyle(Paint.Style.FILL);
        pincel.setColor(mezcla(VIOLETA, BRILLANTE, brillo * .8f));
        l.drawPath(foco, pincel);
        pincel.setColor(0xFF1F1240);
        l.drawCircle(54, 48, 5.8f, pincel);
        if (ojo > 0.15f) l.drawOval(80.2f, 48 - 5.8f * ojo, 91.8f, 48 + 5.8f * ojo, pincel);
        pincel.setStyle(Paint.Style.STROKE);
        if (ojo <= 0.15f) l.drawPath(guino, pincel);
        l.drawPath(boca, pincel);
        pincel.setColor(mezcla(0xFFEDE7FF, 0xFFFFFFFF, brillo));
        l.drawPath(rayas, pincel);
        l.restoreToCount(capa);
        l.restore();
    }
}
