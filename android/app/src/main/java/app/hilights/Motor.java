package app.hilights;

import android.content.Context;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** Prende Python y el servidor una sola vez, lo pida la app, el widget o el botón. Nunca desde el hilo de la pantalla. */
final class Motor {
    private Motor() {}

    static synchronized PyObject arranque(Context c) {
        if (!Python.isStarted()) Python.start(new AndroidPlatform(c.getApplicationContext()));
        return Python.getInstance().getModule("arranque");
    }

    static String iniciar(Context c) {
        return arranque(c).callAttr("iniciar", c.getFilesDir().getAbsolutePath()).toString();
    }

    /** Copia los moods de la app a donde los leen el widget y el botón, sin tener que prender Python. */
    static void copiarMoods(Context c) {
        iniciar(c);
        Datos.guardarMoods(c, arranque(c).callAttr("moods").toString());
        WidgetMoods.dibujarTodos(c);
    }

    /** Reactiva lo apagado «solo esta vez» que ya tenía que volver, y agenda el próximo. */
    static void volver(Context c) {
        iniciar(c);
        arranque(c).callAttr("volver");
    }

    /** Devuelve "" si salió bien, o qué falló. */
    static String aplicar(Context c, String mood) {
        iniciar(c);
        return arranque(c).callAttr("aplicar", mood).toString();
    }
}
