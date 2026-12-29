package com.luckin.clone.probe;

import android.app.Activity;
import android.app.Instrumentation;
import android.app.UiAutomation;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.MotionEvent;

/** Send a fixed number of MOVEs on a clock, independent of app acknowledgments. */
public final class PacedSwipe extends Instrumentation {
    private Bundle arguments;

    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        this.arguments = arguments;
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try {
            if (Build.VERSION.SDK_INT < 31) throw new IllegalStateException("Requires API 31");
            String[] path = arguments.getString("path", "").split(" ");
            int hz = Integer.parseInt(arguments.getString("hz", "0"));
            if (path.length != 5 || !path[4].equals("850") || hz < 30 || hz > 120) {
                throw new IllegalArgumentException("Expected a calibrated 850 ms drag at 30 to 120 Hz");
            }
            UiAutomation ui = getUiAutomation(UiAutomation.FLAG_DONT_USE_ACCESSIBILITY);
            int count = swipe(ui, Integer.parseInt(path[0]), Integer.parseInt(path[1]),
                    Integer.parseInt(path[2]), Integer.parseInt(path[3]), hz);
            result.putInt("moves", count);
            finish(Activity.RESULT_OK, result);
        } catch (RuntimeException e) {
            result.putString("error", e.toString());
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private static int swipe(UiAutomation ui, int x1, int y1, int x2, int y2, int hz) {
        final int duration = 850;
        int count = 0;
        long down = SystemClock.uptimeMillis();
        send(ui, down, MotionEvent.ACTION_DOWN, x1, y1);
        // DOWN can wait for the window to synchronize. Keep that setup
        // delay outside the clock driving the 850 ms of movement.
        long start = SystemClock.uptimeMillis();
        try {
            for (int i = 1; i * 1000 < duration * hz; i++) {
                int elapsed = Math.round(i * 1000f / hz);
                until(start + elapsed);
                float f = elapsed / (float) duration;
                send(ui, down, MotionEvent.ACTION_MOVE, x1 + (x2 - x1) * f, y1 + (y2 - y1) * f);
                count++;
            }
            until(start + duration);
            send(ui, down, MotionEvent.ACTION_UP, x2, y2);
            return count;
        } catch (RuntimeException e) {
            send(ui, down, MotionEvent.ACTION_CANCEL, x1, y1);
            throw e;
        }
    }

    private static void until(long deadline) {
        long delay = deadline - SystemClock.uptimeMillis();
        if (delay > 0) SystemClock.sleep(delay);
    }

    private static void send(UiAutomation ui, long down, int action, float x, float y) {
        MotionEvent.PointerProperties finger = new MotionEvent.PointerProperties();
        finger.toolType = MotionEvent.TOOL_TYPE_FINGER;
        finger.id = 0;
        MotionEvent.PointerCoords point = new MotionEvent.PointerCoords();
        point.x = x;
        point.y = y;
        point.pressure = action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL ? 0 : 1;
        point.size = 1;
        MotionEvent event = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, 1,
                new MotionEvent.PointerProperties[] {finger}, new MotionEvent.PointerCoords[] {point},
                0, 0, 1f, 1f, 0, 0, InputDevice.SOURCE_TOUCHSCREEN, 0);
        try {
            if (!ui.injectInputEvent(event, false)) {
                throw new IllegalStateException("Failed to inject motion");
            }
        } finally {
            event.recycle();
        }
    }
}
