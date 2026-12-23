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

/** La franja que abre el botón «Moods»: los círculos de colores en fila. Un toque aplica y se cierra. */
public class Franja extends Activity implements SharedPreferences.OnSharedPreferenceChangeListener {
    private TextView aviso;
    private String pedido;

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
        setContentView(R.layout.franja);
        Window v = getWindow();
        v.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        WindowManager.LayoutParams p = v.getAttributes();
        p.gravity = Gravity.BOTTOM;
        p.y = Math.round(16 * getResources().getDisplayMetrics().density);
        v.setAttributes(p);

        aviso = findViewById(R.id.aviso);
        List<Datos.Mood> moods = moods();
        LinearLayout lista = findViewById(R.id.lista);
        for (Datos.Mood m : moods) {
            View uno = getLayoutInflater().inflate(R.layout.franja_mood, lista, false);
            ((ImageView) uno.findViewById(R.id.circulo)).setImageBitmap(Dibujo.circulo(this, m.colores, 52));
            ((TextView) uno.findViewById(R.id.nombre)).setText(m.nombre);
            uno.setContentDescription("Aplicar " + m.nombre);
            uno.setOnClickListener(x -> {
                pedido = m.nombre;
                aviso.setText("Aplicando " + m.nombre + "…");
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
            aviso.postDelayed(this::finish, 500);
        } else if (e[0].equals(Datos.FALLO)) {
            aviso.setText(e[2]);
        }
    }
}
