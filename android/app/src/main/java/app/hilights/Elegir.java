package app.hilights;

import android.app.Activity;
import android.os.Bundle;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

/** Lista de moods con casillas. La usan el widget (ElegirMoods) y el botón de la barra (ElegirBoton). */
abstract class Elegir extends Activity {
    private final List<CheckBox> casillas = new ArrayList<>();
    TextView aviso;

    /** null si no se puede seguir (la pantalla se cierra). */
    abstract String titulo();

    abstract List<String> elegidos();

    /** Cuántos vienen marcados si todavía no se eligió ninguno. */
    abstract int marcadosAlEmpezar();

    abstract int maximo();

    abstract boolean puedeQuedarVacio();

    abstract void guardar(List<String> nombres);

    /** Lo propio de cada pantalla, además de la lista. */
    void preparar() {}

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        String titulo = titulo();
        if (titulo == null) {
            finish();
            return;
        }
        setContentView(R.layout.elegir);
        ((TextView) findViewById(R.id.titulo)).setText(titulo);
        aviso = findViewById(R.id.aviso);
        findViewById(R.id.cancelar).setOnClickListener(v -> finish());
        findViewById(R.id.guardar).setOnClickListener(v -> controlar());
        preparar();
        aviso.setText("Cargando los moods…");
        new Thread(() -> {
            try {
                Motor.copiarMoods(this);
            } catch (Throwable e) {
                android.util.Log.e("Hi-lights", "No se leyeron los moods", e);
            }
            runOnUiThread(this::mostrar);
        }).start();
    }

    private void mostrar() {
        if (isDestroyed()) return;
        List<Datos.Mood> moods = Datos.moods(this);
        List<String> elegidos = elegidos();
        LinearLayout lista = findViewById(R.id.lista);
        for (Datos.Mood m : moods) {
            CheckBox c = (CheckBox) getLayoutInflater().inflate(R.layout.elegir_mood, lista, false);
            c.setText(m.nombre);
            c.setChecked(elegidos.isEmpty() ? casillas.size() < marcadosAlEmpezar() : elegidos.contains(m.nombre));
            casillas.add(c);
            lista.addView(c);
        }
        aviso.setText(moods.isEmpty() ? "Todavía no hay moods: creá uno en Hi-lights primero." : "");
    }

    private void controlar() {
        if (casillas.isEmpty()) return;
        List<String> nombres = new ArrayList<>();
        for (CheckBox c : casillas) if (c.isChecked()) nombres.add(c.getText().toString());
        if (nombres.size() > maximo() || nombres.isEmpty() && !puedeQuedarVacio()) {
            aviso.setText(nombres.isEmpty() ? "Elegí al menos uno." : "Entran hasta " + maximo() + ".");
            return;
        }
        findViewById(R.id.guardar).setEnabled(false);
        guardar(nombres);
    }
}
