package app.hilights;

import java.util.List;

/** Qué moods muestra el botón «Moods» de los ajustes rápidos. Se abre manteniendo apretado el botón. */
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
    void guardar(List<String> nombres) {
        Datos.elegirBoton(this, nombres);
        finish();
    }
}
