package app.hilights;

import android.view.View;
import android.widget.RadioButton;
import android.widget.RadioGroup;

import java.util.List;

/** Qué moods muestra el botón «Moods» de los ajustes rápidos y dónde aparecen. Se abre manteniendo apretado el botón. */
public class ElegirBoton extends Elegir {
    @Override
    String titulo() {
        return "¿Qué moods muestra el botón de la barra?";
    }

    @Override
    List<String> elegidos() {
        return Datos.boton(this);
    }

    @Override
    int marcadosAlEmpezar() {
        return Integer.MAX_VALUE;  // sin elegir, los muestra todos
    }

    @Override
    int maximo() {
        return Integer.MAX_VALUE;  // la franja se desliza
    }

    @Override
    boolean puedeQuedarVacio() {
        return false;
    }

    @Override
    void preparar() {
        findViewById(R.id.donde).setVisibility(View.VISIBLE);
        ((RadioButton) findViewById(R.id.lados).findViewWithTag(Datos.lado(this))).setChecked(true);
    }

    @Override
    void guardar(List<String> nombres) {
        RadioGroup lados = findViewById(R.id.lados);
        Datos.elegirLado(this, (String) lados.findViewById(lados.getCheckedRadioButtonId()).getTag());
        Datos.elegirBoton(this, nombres);
        finish();
    }
}
