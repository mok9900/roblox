package qa.aster.probe;
import android.app.Activity;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.util.Log;
import android.widget.TextView;
import java.net.HttpURLConnection;
import java.net.URL;
import java.io.InputStream;

public final class LocationProbe extends Activity {
  private LocationManager lm;
  private String phase;
  private final Handler h = new Handler(Looper.getMainLooper());
  private final LocationListener listener = loc -> report("update", loc);
  void report(String kind, Location loc) {
    if(loc==null) { Log.i("ASTER_QA",phase+" "+kind+" absent"); return; }
    boolean mock = android.os.Build.VERSION.SDK_INT >= 31 ? loc.isMock() : loc.isFromMockProvider();
    Log.i("ASTER_QA",phase+" "+kind+" provider="+loc.getProvider()+" mock="+mock+" lat="+loc.getLatitude()+" lon="+loc.getLongitude()+" ageMs="+((android.os.SystemClock.elapsedRealtimeNanos()-loc.getElapsedRealtimeNanos())/1000000)+" accuracy="+loc.getAccuracy());
  }
  @Override public void onCreate(Bundle b) {
    super.onCreate(b);
    phase=getIntent().getStringExtra("phase");
    if(phase==null)phase="unknown";
    TextView t=new TextView(this); t.setText("Isolated location and network observer: "+phase); setContentView(t);
    lm=(LocationManager)getSystemService(LOCATION_SERVICE);
    for(String provider: new String[]{"gps","network","fused"}) {
      try { report("last-"+provider,lm.getLastKnownLocation(provider)); lm.requestLocationUpdates(provider,0,0,listener); }
      catch(Exception e) { Log.i("ASTER_QA",phase+" provider="+provider+" error="+e.getClass().getSimpleName()); }
    }
    new Thread(()->{
      HttpURLConnection c=null;
      try {
        c=(HttpURLConnection)new URL("http://10.0.2.2:18080/probe").openConnection();
        c.setConnectTimeout(5000); c.setReadTimeout(5000);
        int status=c.getResponseCode();
        byte[] actual=new byte[64];int n;
        try(InputStream in=c.getInputStream()){ n=in.read(actual); }
        String body=n>0?new String(actual,0,n,java.nio.charset.StandardCharsets.UTF_8):"";
        Log.i("ASTER_QA",phase+" HTTP status="+status+" expectedPayload="+body.equals("ASTER_NETWORK_OK"));
      }catch(Exception e){Log.i("ASTER_QA",phase+" HTTP error="+e.getClass().getSimpleName());}
      finally{if(c!=null)c.disconnect();}
      HttpURLConnection tls=null;
      try {
        tls=(HttpURLConnection)new URL("https://example.com/").openConnection();
        tls.setConnectTimeout(7000);tls.setReadTimeout(7000);
        Log.i("ASTER_QA",phase+" HTTPS status="+tls.getResponseCode());
      } catch(Exception e){Log.i("ASTER_QA",phase+" HTTPS error="+e.getClass().getSimpleName());}
      finally{if(tls!=null)tls.disconnect();}
    }).start();
    h.postDelayed(()->{for(String provider:new String[]{"gps","network","fused"})try{report("final-"+provider,lm.getLastKnownLocation(provider));}catch(Exception ignored){}},6500);
  }
  @Override public void onDestroy(){if(lm!=null)lm.removeUpdates(listener);h.removeCallbacksAndMessages(null);super.onDestroy();}
}
