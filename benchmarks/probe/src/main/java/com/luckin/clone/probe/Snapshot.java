package com.luckin.clone.probe;

import android.app.Activity;
import android.app.Instrumentation;
import android.app.UiAutomation;
import android.graphics.Rect;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityNodeInfo;
import org.json.JSONArray;

/** Read the current app window without waiting for the carousel to stop animating. */
public final class Snapshot extends Instrumentation {
    private String expected;

    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        expected = arguments.getString("app", "");
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        if (expected.equals("com.luckin.clone") || expected.startsWith("com.luckin.clone.")) {
            UiAutomation automation = getUiAutomation();
            long deadline = SystemClock.uptimeMillis() + 2500;
            do {
                AccessibilityNodeInfo root = automation.getRootInActiveWindow();
                if (root != null && expected.equals(String.valueOf(root.getPackageName()))) {
                    JSONArray labels = new JSONArray();
                    collect(root, labels);
                    if (labels.length() > 0) {
                        result.putString("labels", labels.toString());
                        finish(Activity.RESULT_OK, result);
                        return;
                    }
                }
                SystemClock.sleep(60);
            } while (SystemClock.uptimeMillis() < deadline);
        }
        result.putString("error", "No visible labels for " + expected);
        finish(Activity.RESULT_CANCELED, result);
    }

    private void collect(AccessibilityNodeInfo node, JSONArray labels) {
        if (node == null) return;
        if (node.isVisibleToUser() && expected.equals(String.valueOf(node.getPackageName()))) {
            Rect r = new Rect();
            node.getBoundsInScreen(r);
            if (!r.isEmpty()) {
                for (CharSequence text : new CharSequence[]{node.getText(), node.getContentDescription()}) {
                    if (text != null && text.length() != 0) {
                        labels.put(new JSONArray().put(text.toString()).put(r.left).put(r.top)
                                .put(r.right).put(r.bottom));
                    }
                }
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) collect(node.getChild(i), labels);
    }
}
