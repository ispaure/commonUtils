package io.github.ispaure.commonutils;

import android.Manifest;
import android.content.pm.PackageManager;
import android.os.Build;
import android.util.Base64;
import android.util.Log;
import androidx.activity.ComponentActivity;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import com.google.android.gms.common.ConnectionResult;
import com.google.android.gms.common.GoogleApiAvailability;
import com.google.android.gms.common.api.ApiException;
import com.google.android.gms.nearby.Nearby;
import com.google.android.gms.nearby.connection.*;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

public final class NearbyRoom {
    private final String service;
    private static final String TAG = "NearbyRoom";
    private static final String ALLOW_PERMISSIONS = "Allow Nearby devices in the app’s permissions, then try again.";
    private static final int LIMIT = 16 * 1024;
    private static final int BUFFERED_EVENTS = 256;
    private final int maxPeers;
    private final ComponentActivity activity;
    private final ConnectionsClient client;
    private final ArrayDeque<Event> events = new ArrayDeque<>();
    private final Set<String> pending = new HashSet<>();
    private final Set<String> confirmed = new HashSet<>();
    private final Set<String> connected = new HashSet<>();
    private final Map<Long, Integer> transfers = new HashMap<>();
    private ActivityResultLauncher<String[]> permission;
    private int generation;
    private boolean radioActive;
    private boolean watching;
    private boolean overflow;

    public static final class Event {
        public final String type, endpoint, value;
        public final byte[] data;

        Event(String type, String endpoint, String value, byte[] data) {
            this.type = type;
            this.endpoint = endpoint;
            this.value = value;
            this.data = data;
        }
    }

    public NearbyRoom(ComponentActivity activity, String service, int maxPeers) {
        this.service = service;
        this.maxPeers = maxPeers;
        this.activity = activity;
        this.client = Nearby.getConnectionsClient(activity);
    }

    private void event(String kind, String endpoint, String value, byte[] data) {
        if (overflow) return;
        if (events.size() >= BUFFERED_EVENTS) {
            events.clear();
            overflow = true;
            events.add(new Event("error", "", "Nearby received too much data. Try again.", null));
            client.stopAllEndpoints();
            return;
        }
        events.add(new Event(kind, endpoint, value, data));
    }

    public Event poll() {
        return events.poll();
    }

    private int playServicesAvailability() {
        return GoogleApiAvailability.getInstance().isGooglePlayServicesAvailable(activity);
    }

    private void withPermission(Runnable run) {
        int availability = playServicesAvailability();
        if (availability != ConnectionResult.SUCCESS) {
            Log.w(TAG, "Play services availability code " + availability);
            event("error", "", playServicesHelp(availability), null);
            return;
        }
        ArrayList<String> required = new ArrayList<>();
        if (Build.VERSION.SDK_INT >= 31) {
            required.add(Manifest.permission.BLUETOOTH_ADVERTISE);
            required.add(Manifest.permission.BLUETOOTH_CONNECT);
            required.add(Manifest.permission.BLUETOOTH_SCAN);
        }
        if (Build.VERSION.SDK_INT >= 33) {
            required.add(Manifest.permission.NEARBY_WIFI_DEVICES);
        } else {
            required.add(Manifest.permission.ACCESS_COARSE_LOCATION);
            if (Build.VERSION.SDK_INT >= 29) required.add(Manifest.permission.ACCESS_FINE_LOCATION);
        }
        if (allowed(required)) {
            run.run();
            return;
        }
        int epoch = generation;
        permission = activity.getActivityResultRegistry().register(service + "-permission-" + epoch,
            new ActivityResultContracts.RequestMultiplePermissions(), result -> {
                if (generation != epoch) return;
                permission.unregister();
                permission = null;
                if (allowed(required)) {
                    run.run();
                } else {
                    event("error", "", permissionHelp(), null);
                }
            });
        permission.launch(required.toArray(new String[0]));
    }

    private boolean allowed(ArrayList<String> required) {
        return required.stream().allMatch(name ->
            activity.checkSelfPermission(name) == PackageManager.PERMISSION_GRANTED);
    }

    private static String playServicesHelp(int status) {
        switch (status) {
            case ConnectionResult.SERVICE_DISABLED:
                return "Enable Google Play services in Settings, then try again.";
            case ConnectionResult.SERVICE_VERSION_UPDATE_REQUIRED:
                return "Update Google Play services, then try again.";
            case ConnectionResult.SERVICE_UPDATING:
                return "Google Play services is updating. Try again shortly.";
            case ConnectionResult.SERVICE_MISSING:
                return "Google Nearby needs Google Play services on this phone.";
            case ConnectionResult.SERVICE_INVALID:
                return "Check that Google Play services and the Play Store are installed and enabled.";
            default:
                return "Google Play services is unavailable. Try again or use shared Wi-Fi.";
        }
    }

    private String permissionHelp() {
        return Build.VERSION.SDK_INT >= 33 ? ALLOW_PERMISSIONS
            : "Allow Nearby devices and Location where listed in the app’s permissions, then try again.";
    }

    public void advertise(String label) {
        stop();
        int epoch = generation;
        withPermission(() -> {
            radioActive = true;
            client.startAdvertising(label, service, lifecycle(epoch),
                    new AdvertisingOptions.Builder().setStrategy(Strategy.P2P_STAR).build())
                .addOnSuccessListener(unused -> started(epoch))
                .addOnFailureListener(error -> startFailed(epoch, error, "Couldn’t open a nearby room."));
        });
    }

    public void discover() {
        stop();
        int epoch = generation;
        watching = true;
        withPermission(() -> {
            radioActive = true;
            client.startDiscovery(service, new EndpointDiscoveryCallback() {
                    @Override public void onEndpointFound(String endpoint, DiscoveredEndpointInfo info) {
                        if (generation == epoch && watching) event("found", endpoint, info.getEndpointName(), null);
                    }

                    @Override public void onEndpointLost(String endpoint) {
                        if (generation == epoch && watching) event("lost", endpoint, "", null);
                    }
                }, new DiscoveryOptions.Builder().setStrategy(Strategy.P2P_STAR).build())
                .addOnSuccessListener(unused -> started(epoch))
                .addOnFailureListener(error -> startFailed(epoch, error, "Couldn’t look for nearby rooms."));
        });
    }

    private void started(int epoch) {
        if (generation == epoch) {
            Log.d(TAG, watching ? "Discovery started" : "Advertising started");
            event("started", "", "", null);
        }
    }

    private void startFailed(int epoch, Exception error, String message) {
        if (generation != epoch) return;
        if (error instanceof ApiException) {
            int status = ((ApiException) error).getStatusCode();
            Log.w(TAG, "Nearby startup status " + status);
            switch (status) {
                case ConnectionsStatusCodes.MISSING_PERMISSION_NEARBY_WIFI_DEVICES:
                case ConnectionsStatusCodes.MISSING_PERMISSION_BLUETOOTH_ADVERTISE:
                case ConnectionsStatusCodes.MISSING_PERMISSION_BLUETOOTH_CONNECT:
                case ConnectionsStatusCodes.MISSING_PERMISSION_BLUETOOTH_SCAN:
                case ConnectionsStatusCodes.MISSING_PERMISSION_ACCESS_COARSE_LOCATION:
                case ConnectionsStatusCodes.MISSING_PERMISSION_ACCESS_FINE_LOCATION:
                    message = permissionHelp();
                    break;
                case ConnectionsStatusCodes.MISSING_SETTING_LOCATION_MUST_BE_ON:
                    message = "Turn on Location, then try again.";
                    break;
                // STATUS_BLUETOOTH_ERROR is an alias of STATUS_RADIO_ERROR.
                case ConnectionsStatusCodes.STATUS_RADIO_ERROR:
                    message = "Turn on Bluetooth and Wi-Fi, then try again.";
                    break;
                default:
                    message += " Check Bluetooth and Wi-Fi, then try again.";
            }
        }
        failed(epoch, "", message);
    }

    private void failed(int epoch, String endpoint, String message) {
        if (generation == epoch) event(endpoint.isEmpty() ? "error" : "failed", endpoint, message, null);
    }

    public void pauseDiscovery() {
        watching = false;
        if (radioActive && playServicesAvailability() == ConnectionResult.SUCCESS) client.stopDiscovery();
    }

    public void request(String endpoint, String label) {
        int epoch = generation;
        client.requestConnection(label, endpoint, lifecycle(epoch)).addOnFailureListener(
            error -> failed(epoch, endpoint, "Couldn’t connect to that nearby room."));
    }

    private ConnectionLifecycleCallback lifecycle(int epoch) {
        return new ConnectionLifecycleCallback() {
            @Override public void onConnectionInitiated(String endpoint, ConnectionInfo info) {
                if (generation != epoch) return;
                if (pending.size() + connected.size() >= maxPeers) {
                    client.rejectConnection(endpoint);
                    return;
                }
                byte[] token = info.getRawAuthenticationToken();
                if (token == null || token.length < 4) {
                    client.rejectConnection(endpoint);
                    failed(epoch, endpoint, "Couldn’t verify the nearby connection.");
                    return;
                }
                // Match the pinned Nearby Swift SDK’s human-readable UKEY2 code.
                String code = Base64.encodeToString(token, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING)
                    .substring(0, 5).toUpperCase(Locale.ROOT);
                pending.add(endpoint);
                event("verify", endpoint, code, null);
            }

            @Override public void onConnectionResult(String endpoint, ConnectionResolution result) {
                if (generation != epoch) return;
                pending.remove(endpoint);
                if (result.getStatus().isSuccess() && confirmed.remove(endpoint)) {
                    connected.add(endpoint);
                    event("ready", endpoint, "", null);
                } else {
                    confirmed.remove(endpoint);
                    client.disconnectFromEndpoint(endpoint);
                    failed(epoch, endpoint, "Nearby pairing was declined or interrupted.");
                }
            }

            @Override public void onDisconnected(String endpoint) {
                if (generation != epoch) return;
                pending.remove(endpoint);
                confirmed.remove(endpoint);
                connected.remove(endpoint);
                event("closed", endpoint, "", null);
            }
        };
    }

    public void confirm(String endpoint, boolean allow) {
        if (!pending.contains(endpoint)) return;
        if (allow) {
            int epoch = generation;
            confirmed.add(endpoint);
            client.acceptConnection(endpoint, new PayloadCallback() {
                @Override public void onPayloadReceived(String sender, Payload payload) {
                    if (generation != epoch || !connected.contains(sender)) return;
                    byte[] data = payload.getType() == Payload.Type.BYTES ? payload.asBytes() : null;
                    if (data == null || data.length == 0 || data.length > LIMIT) {
                        disconnect(sender);
                    } else {
                        event("bytes", sender, "", data);
                    }
                }

                @Override public void onPayloadTransferUpdate(String sender, PayloadTransferUpdate update) {
                    if (generation != epoch || update.getStatus() == PayloadTransferUpdate.Status.IN_PROGRESS) {
                        return;
                    }
                    Integer transfer = transfers.remove(update.getPayloadId());
                    if (transfer != null) {
                        String kind = update.getStatus() == PayloadTransferUpdate.Status.SUCCESS ? "sent" : "send_failed";
                        event(kind, sender, transfer.toString(), null);
                    }
                }
            }).addOnFailureListener(error -> failed(epoch, endpoint, "Couldn’t confirm the nearby connection."));
        } else {
            client.rejectConnection(endpoint);
            pending.remove(endpoint);
        }
    }

    public void send(String endpoint, int transfer, byte[] data) {
        if (!connected.contains(endpoint)) {
            event("send_failed", endpoint, Integer.toString(transfer), null);
            return;
        }
        int epoch = generation;
        Payload payload = Payload.fromBytes(data);
        transfers.put(payload.getId(), transfer);
        client.sendPayload(endpoint, payload).addOnFailureListener(error -> {
            if (generation == epoch && transfers.remove(payload.getId()) != null) {
                event("send_failed", endpoint, Integer.toString(transfer), null);
            }
        });
    }

    public void disconnect(String endpoint) {
        client.disconnectFromEndpoint(endpoint);
    }

    public void stop() {
        generation++;
        if (permission != null) {
            permission.unregister();
            permission = null;
        }
        watching = false;
        if (radioActive && playServicesAvailability() == ConnectionResult.SUCCESS) {
            client.stopDiscovery();
            client.stopAdvertising();
            client.stopAllEndpoints();
        }
        radioActive = false;
        pending.clear();
        confirmed.clear();
        connected.clear();
        transfers.clear();
        events.clear();
        overflow = false;
    }
}
