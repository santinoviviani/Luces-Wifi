package app.hilights;

import android.appwidget.AppWidgetManager;
import android.content.Intent;

import java.util.List;

/** Se abre al poner el widget (o al mantenerlo apretado y tocar Configurar): qué moods lleva. */
public class ElegirMoods extends Elegir {
    private int widget;

    @Override
    String titulo() {
        setResult(RESULT_CANCELED);  // si se sale sin elegir, el widget no se agrega
        widget = getIntent().getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID);
        return AppWidgetManager.getInstance(this).getAppWidgetInfo(widget) == null ? null : "¿Qué moods lleva el widget?";
    }

    @Override
    List<String> elegidos() {
        return Datos.elegidos(this, widget);
    }

    @Override
    int marcadosAlEmpezar() {
        return 4;
    }

    @Override
    int maximo() {
        return WidgetMoods.MAXIMO;
    }

    @Override
    boolean puedeQuedarVacio() {
        return false;
    }

    @Override
    void guardar(List<String> nombres) {
        Datos.elegir(this, widget, nombres);
        WidgetMoods.dibujar(this, AppWidgetManager.getInstance(this), widget);
        setResult(RESULT_OK, new Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widget));
        finish();
    }
}
