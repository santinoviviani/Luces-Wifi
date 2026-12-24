package app.hilights;

import android.app.Activity;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

/** La franja que abre el botón «Moods»: los círculos de colores, contra el borde elegido. Un toque aplica y se cierra. */
public class Franja extends Activity implements SharedPreferences.OnSharedPreferenceChangeListener {
    private TextView aviso;
    private String pedido;
    private FondoHumo humo;
    private ImageView conAro;  // el círculo que se tocó
    private Datos.Mood suyo;

    /** Los que se eligieron manteniendo apretado el botón; si no se eligió ninguno, todos. */
    private List<Datos.Mood> moods() {
        List<String> elegidos = Datos.boton(this);
        List<Datos.Mood> todos = Datos.moods(this), n = new ArrayList<>();
        for (Datos.Mood m : todos) if (elegidos.contains(m.nombre)) n.add(m);
        return n.isEmpty() ? todos : n;
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        String lado = Datos.lado(this);
        boolean columna = lado.equals(Datos.IZQUIERDA) || lado.equals(Datos.DERECHA);
        float dp = getResources().getDisplayMetrics().density;
        setContentView(columna ? R.layout.franja_columna : R.layout.franja);
        Window v = getWindow();
        v.setLayout(columna ? Math.round(108 * dp) : ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        WindowManager.LayoutParams p = v.getAttributes();
        p.gravity = lado.equals(Datos.ARRIBA) ? Gravity.TOP : lado.equals(Datos.IZQUIERDA) ? Gravity.LEFT | Gravity.CENTER_VERTICAL
                : lado.equals(Datos.DERECHA) ? Gravity.RIGHT | Gravity.CENTER_VERTICAL : Gravity.BOTTOM;
        if (columna) p.x = Math.round(12 * dp);
        else p.y = Math.round(16 * dp);
        v.setAttributes(p);

        aviso = findViewById(R.id.aviso);
        humo = new FondoHumo(24 * dp);
        View todo = ((ViewGroup) findViewById(android.R.id.content)).getChildAt(0);
        int[] margen = {todo.getPaddingLeft(), todo.getPaddingTop(), todo.getPaddingRight(), todo.getPaddingBottom()};
        todo.setBackground(humo);
        todo.setPadding(margen[0], margen[1], margen[2], margen[3]);
        List<Datos.Mood> moods = moods();
        LinearLayout lista = findViewById(R.id.lista);
        for (Datos.Mood m : moods) {
            View uno = getLayoutInflater().inflate(R.layout.franja_mood, lista, false);
            ImageView circulo = uno.findViewById(R.id.circulo);
            circulo.setImageBitmap(Dibujo.circulo(this, m.colores, 52, false));
            ((TextView) uno.findViewById(R.id.nombre)).setText(m.nombre);
            uno.setContentDescription("Aplicar " + m.nombre);
            uno.setOnClickListener(x -> {
                pedido = m.nombre;
                aviso.setText("Aplicando " + m.nombre + "…");
                if (conAro != null) conAro.setImageBitmap(Dibujo.circulo(this, suyo.colores, 52, false));
                conAro = circulo;
                suyo = m;
                circulo.setImageBitmap(Dibujo.circulo(this, m.colores, 52, true));
                int[] suya = new int[2], base = new int[2];
                circulo.getLocationInWindow(suya);
                todo.getLocationInWindow(base);
                humo.salir(Humo.colores(m.colores), suya[0] - base[0] + circulo.getWidth() / 2f, suya[1] - base[1] + circulo.getHeight() / 2f);
                WidgetMoods.humo(this, Humo.colores(m.colores), m.nombre);
                AplicarMood.pedir(this, m.nombre);
            });
            lista.addView(uno);
        }
        aviso.setText(moods.isEmpty() ? "Abrí Hi-lights una vez para cargar tus moods." : "Moods");
    }

    @Override
    protected void onStart() {
        super.onStart();
        Datos.archivo(this).registerOnSharedPreferenceChangeListener(this);
    }

    @Override
    protected void onStop() {
        Datos.archivo(this).unregisterOnSharedPreferenceChangeListener(this);
        super.onStop();
        finish();
    }

    @Override
    public void onSharedPreferenceChanged(SharedPreferences p, String clave) {
        if (!Datos.ESTADO.equals(clave)) return;
        String[] e = Datos.estado(this);
        if (e == null || !e[1].equals(pedido)) return;
        if (e[0].equals(Datos.LISTO)) {
            aviso.setText("Listo");
            aviso.postDelayed(this::finish, Math.max(500, Humo.DURA + 600 - humo.hace()));  // que se vea el humo
        } else if (e[0].equals(Datos.FALLO)) {
            aviso.setText(e[2]);
            humo.irse();
        }
    }
}
