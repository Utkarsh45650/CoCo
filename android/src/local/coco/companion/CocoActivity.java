package local.coco.companion;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.net.http.SslError;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.util.Arrays;

public class CocoActivity extends Activity {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private WebView web;
    private LinearLayout panel;
    private TextView status;
    private Button retry;
    private NsdManager nsd;
    private NsdManager.DiscoveryListener discovery;
    private PermissionRequest microphone;
    private String host, discovered;
    private boolean ready, failed;
    private int generation;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        nsd = (NsdManager)getSystemService(NSD_SERVICE);
        FrameLayout root = new FrameLayout(this);
        if (Build.VERSION.SDK_INT >= 30) {
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return insets;
            });
        }
        web = new WebView(this);
        root.addView(web);
        panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setGravity(Gravity.CENTER);
        panel.setPadding(40, 40, 40, 40);
        panel.setBackgroundColor(0xfff8f8f4);
        status = new TextView(this);
        status.setGravity(Gravity.CENTER);
        status.setTextSize(20);
        panel.addView(status);
        retry = new Button(this);
        retry.setText("Find Coco again");
        retry.setOnClickListener(v -> connect());
        panel.addView(retry);
        root.addView(panel);
        setContentView(root);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !trustedOrigin(request.getUrl());
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame() && trustedOrigin(request.getUrl())) connectionFailed();
            }
            @Override public void onReceivedSslError(WebView view, SslErrorHandler decision, SslError error) {
                decision.cancel();
                if (trustedOrigin(Uri.parse(error.getUrl()))) connectionFailed();
            }
            @Override public void onPageFinished(WebView view, String url) {
                if (!failed && trustedOrigin(Uri.parse(url))) {
                    ready = true;
                    panel.setVisibility(View.GONE);
                    stopDiscovery();
                }
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest request) {
                if (!trustedOrigin(request.getOrigin()) || !Arrays.asList(request.getResources()).contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE)) {
                    request.deny();
                    return;
                }
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                    request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
                } else {
                    if (microphone != null) microphone.deny();
                    microphone = request;
                    requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1);
                }
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest request) {
                if (microphone == request) microphone = null;
            }
        });
        connect();
    }

    private boolean trustedOrigin(Uri uri) {
        return host != null && "https".equals(uri.getScheme()) && host.equals(uri.getHost()) && uri.getPort() == 8443;
    }

    private void connect() {
        stopDiscovery();
        final int attempt = ++generation;
        ready = false;
        discovered = null;
        panel.setVisibility(View.VISIBLE);
        status.setText("Finding Coco on your Wi-Fi…");
        retry.setVisibility(View.GONE);
        discovery = new NsdManager.DiscoveryListener() {
            public void onServiceFound(NsdServiceInfo service) {
                if (!"Coco".equals(service.getServiceName())) return;
                nsd.resolveService(service, new NsdManager.ResolveListener() {
                    public void onResolveFailed(NsdServiceInfo info, int reason) {}
                    public void onServiceResolved(NsdServiceInfo info) {
                        InetAddress address = info.getHost();
                        if (!(address instanceof Inet4Address) || !address.isSiteLocalAddress() || info.getPort() != 8443) return;
                        runOnUiThread(() -> {
                            if (attempt != generation || ready) return;
                            discovered = address.getHostAddress();
                            if (failed && !discovered.equals(host)) load(discovered);
                        });
                    }
                });
            }
            public void onServiceLost(NsdServiceInfo info) {}
            public void onDiscoveryStarted(String type) {}
            public void onDiscoveryStopped(String type) {}
            public void onStartDiscoveryFailed(String type, int error) {}
            public void onStopDiscoveryFailed(String type, int error) {}
        };
        try { nsd.discoverServices("_coco._tcp.", NsdManager.PROTOCOL_DNS_SD, discovery); }
        catch (RuntimeException e) { discovery = null; }
        load("coco.local");
        handler.postDelayed(() -> {
            if (attempt != generation || ready) return;
            tryAlternateAddress();
            retry.setVisibility(View.VISIBLE);
            status.setText("Looking for Coco. Check that the Pi is connected to your hotspot or Wi-Fi.");
        }, 6000);
    }

    private void load(String address) {
        failed = false;
        host = address;
        web.loadUrl("https://" + address + ":8443/");
    }

    private boolean tryAlternateAddress() {
        String address = discovered != null ? discovered : getString(R.string.hotspot_address);
        if (address.isEmpty() || address.equals(host)) return false;
        load(address);
        return true;
    }

    private void connectionFailed() {
        failed = true;
        ready = false;
        if (tryAlternateAddress()) return;
        panel.setVisibility(View.VISIBLE);
        status.setText("Couldn’t connect to your Coco. Check the Pi and your Wi-Fi.");
        retry.setVisibility(View.VISIBLE);
    }

    private void stopDiscovery() {
        if (discovery != null) {
            try { nsd.stopServiceDiscovery(discovery); } catch (IllegalArgumentException ignored) {}
            discovery = null;
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == 1 && microphone != null) {
            if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED && trustedOrigin(microphone.getOrigin()))
                microphone.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
            else microphone.deny();
            microphone = null;
        }
    }

    @Override public void onDestroy() {
        generation++;
        handler.removeCallbacksAndMessages(null);
        stopDiscovery();
        web.destroy();
        super.onDestroy();
    }
}
