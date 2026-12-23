package app.hilights;

import android.app.Activity;
import android.os.Bundle;
import android.util.Log;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

/** Prende el servidor de Hi-lights (Python) adentro del celular y muestra su pantalla. */
public class MainActivity extends Activity {
    private FrameLayout marco;
    private WebView web;
    private TextView aviso;

    @Override
    protected void onCreate(Bundle estado) {
        super.onCreate(estado);
        marco = new FrameLayout(this);
        marco.setBackgroundColor(getColor(R.color.fondo));
        // La pantalla no queda debajo de la barra de estado, los gestos ni el teclado
        marco.setOnApplyWindowInsetsListener((v, m) -> {
            v.setPadding(m.getSystemWindowInsetLeft(), m.getSystemWindowInsetTop(),
                    m.getSystemWindowInsetRight(), m.getSystemWindowInsetBottom());
            return m.consumeSystemWindowInsets();
        });
        aviso = new TextView(this);
        aviso.setText("Abriendo Hi-lights…");
        aviso.setTextColor(0xFFB9B9C2);
        aviso.setTextSize(16);
        aviso.setTextIsSelectable(true);
        aviso.setPadding(48, 48, 48, 48);
        marco.addView(aviso);
        setContentView(marco);

        new Thread(() -> {
            try {
                String url = Motor.iniciar(this);
                runOnUiThread(() -> mostrar(url));
                Log.i("Hi-lights", Motor.arranque(this).callAttr("revisar").toString());
                Motor.copiarMoods(this);
            } catch (Throwable e) {
                Log.e("Hi-lights", "No arrancó", e);
                runOnUiThread(() -> aviso.setText("No se pudo abrir Hi-lights.\n\n" + e));
            }
        }).start();
    }

    private void mostrar(String url) {
        if (isDestroyed()) return;
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.fondo));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        web.setWebChromeClient(new WebChromeClient());  // para los «¿Borrar…?»
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest p) {
                return !"127.0.0.1".equals(p.getUrl().getHost());  // nada de afuera adentro de la app
            }

            @Override
            public void onPageFinished(WebView v, String u) {
                aviso.setVisibility(View.GONE);
                BotonFranja.ofrecer(MainActivity.this);
            }
        });
        marco.addView(web, 0, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        web.loadUrl(url);
    }

    /** Al volver: un mood del widget o del botón pudo cambiar las luces. */
    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.evaluateJavascript("typeof releerCallada === 'function' && luces.forEach(releerCallada)", null);
    }

    /** Al salir: el widget y el botón se ponen al día con los moods creados, renombrados o borrados. */
    @Override
    protected void onPause() {
        super.onPause();
        if (web == null) return;
        android.content.Context c = getApplicationContext();
        new Thread(() -> {
            try {
                Motor.copiarMoods(c);
            } catch (Throwable e) {
                Log.e("Hi-lights", "No se copiaron los moods", e);
            }
        }).start();
    }

    /** Atrás: cierra la ventana abierta, si hay una; si no, sale sin cortar lo que se esté guardando. */
    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (web == null) {
            super.onBackPressed();
            return;
        }
        web.evaluateJavascript(
                "(()=>{const d=[...document.querySelectorAll('dialog[open]')].pop();if(!d)return false;d.close();return true})()",
                cerro -> {
                    if (!"true".equals(cerro)) moveTaskToBack(true);
                });
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            marco.removeView(web);
            web.destroy();
        }
        super.onDestroy();
    }
}
