package io.github.ispaure.commonutils;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

import com.chaquo.python.Python;
import org.beeware.android.MainActivity;

/** Forward the URL alone to the app. External Intent extras never reach the Python launcher. */
public final class InviteActivity extends Activity {
    private static final String OPEN_INVITE = "io.github.ispaure.commonutils.OPEN_INVITE";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Intent incoming = getIntent();
        if (Intent.ACTION_VIEW.equals(incoming.getAction()) && incoming.getData() != null) {
            Intent launch = new Intent(this, MainActivity.class).setAction(OPEN_INVITE)
                .setData(incoming.getData()).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            startActivity(launch);
        }
        finish();
    }

    /** Call from MainActivity.onCreate and onNewIntent. */
    public static void deliver(Intent intent) {
        if (OPEN_INVITE.equals(intent.getAction()) && intent.getData() != null) {
            String url = intent.getDataString();
            intent.setData(null);
            Python.getInstance().getModule("commonUtils.integrations.rooms.activation").callAttr("receive_url", url);
        }
    }
}
