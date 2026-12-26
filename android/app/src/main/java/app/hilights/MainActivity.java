package app.hilights;

import android.app.Activity;
import android.net.wifi.WifiManager;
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
    private TextView aviso;  // solo si no se pudo abrir
    private Carita carita;
    private WifiManager.MulticastLock avisosWifi;  // con la app a la vista, Android deja pasar los avisos de la compu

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
        aviso.setTextColor(0xFFB9B9C2);
        aviso.setTextSize(16);
        aviso.setTextIsSelectable(true);
        aviso.setPadding(48, 48, 48, 48);
        marco.addView(aviso);
        carita = new Carita(this);
        FrameLayout todo = new FrameLayout(this);
        todo.addView(marco);
        todo.addView(carita);  // encima de todo, hasta que la pantalla esté lista
        setContentView(todo);
        WifiManager wifi = getApplicationContext().getSystemService(WifiManager.class);
        if (wifi != null) {
            avisosWifi = wifi.createMulticastLock("hilights:avisos");
            avisosWifi.setReferenceCounted(false);
        }

        new Thread(() -> {
            try {
                String url = Motor.iniciar(this);
                runOnUiThread(() -> mostrar(url));
                Log.i("Hi-lights", Motor.arranque(this).callAttr("revisar").toString());
                Motor.copiarMoods(this);
            } catch (Throwable e) {
                Log.e("Hi-lights", "No arrancó", e);
                runOnUiThread(() -> noAbrio(e));
            }
        }).start();
    }

    void noAbrio(Throwable e) {
        carita.setVisibility(View.GONE);
        aviso.setText("No se pudo abrir Hi-lights.\n\n" + e);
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
                cuandoSeVea(20, () -> carita.irse(() -> {
                    if (isDestroyed()) return;
                    carita.setVisibility(View.GONE);
                    aviso.setVisibility(View.GONE);
                    BotonFranja.ofrecer(MainActivity.this);
                }));
            }
        });
        marco.addView(web, 0, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        web.loadUrl(url);
    }

    /** Espera (como mucho un segundo) a que la página tenga las luces: el círculo se abre y ya se ven. */
    private void cuandoSeVea(int veces, Runnable seguir) {
        if (isDestroyed()) return;
        web.evaluateJavascript("!!document.querySelector('.luz')", si -> {
            if ("true".equals(si) || veces <= 0) seguir.run();
            else carita.postDelayed(() -> cuandoSeVea(veces - 1, seguir), 50);
        });
    }

    /** Al volver: un mood del widget o del botón pudo cambiar las luces. */
    @Override
    protected void onResume() {
        super.onResume();
        if (avisosWifi != null) avisosWifi.acquire();
        if (web != null) web.evaluateJavascript("typeof releerCallada === 'function' && luces.forEach(releerCallada)", null);
    }

    /** Al salir: el widget y el botón se ponen al día con los moods creados, renombrados o borrados. */
    @Override
    protected void onPause() {
        super.onPause();
        if (avisosWifi != null && avisosWifi.isHeld()) avisosWifi.release();
        if (web == null) return;
        android.content.Context c = getApplicationContext();
        // El humo del widget queda con los colores que tienen las luces ahora
        web.evaluateJavascript("typeof coloresAmbiente === 'object' && luces.length && luces.every((l) => l.estado !== 'consultando')"
                + " ? [coloresAmbiente, moodActivo || ''] : null", r -> {
            int[] colores;
            String mood;
            try {
                if (r == null || r.equals("null")) return;  // todavía no se leyeron
                org.json.JSONArray a = new org.json.JSONArray(r), cs = a.getJSONArray(0);
                mood = a.getString(1);
                colores = new int[cs.length()];
                for (int i = 0; i < colores.length; i++) {
                    org.json.JSONArray x = cs.getJSONArray(i);
                    colores[i] = android.graphics.Color.rgb(x.getInt(0), x.getInt(1), x.getInt(2));
                }
            } catch (org.json.JSONException e) {
                return;
            }
            if (java.util.Arrays.equals(colores, Datos.humo(c))) return;
            WidgetMoods.humo(c, colores, mood);
            WidgetMoods.dibujarTodos(c);
        });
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
