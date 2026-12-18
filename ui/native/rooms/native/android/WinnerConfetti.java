package io.github.ispaure.commonutils;

import android.app.Activity;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import java.util.Random;

/** A single, noninteractive layer for the match winner. Colours come from the app's palette. */
public final class WinnerConfetti extends View {
    private final int[] leaves, seals;
    private final int highlight;
    private final Chip[] chips = new Chip[220];
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path leaf = new Path(), vein = new Path(), stamp = new Path();
    private final float density;
    private final long start = SystemClock.uptimeMillis();

    private static final class Chip {
        private final float x, delay, speed, drift, spin, size, sway;
        private final int color;
        private final boolean seal;

        Chip(Random random, int index, int[] leaves, int[] seals) {
            x = random.nextFloat();
            delay = random.nextFloat() * .65f;
            speed = 460 + random.nextFloat() * 460;
            drift = 370 * (random.nextFloat() - .5f);
            spin = 720 * (random.nextFloat() - .5f);
            size = .45f + random.nextFloat() * .62f;
            sway = random.nextFloat() * 6.28f;
            seal = seals.length > 0 && (leaves.length == 0 || index % 7 < 2);
            color = seal ? seals[index % seals.length] : leaves[index % leaves.length];
        }
    }

    private static int[] colors(String list) {
        String[] parts = list == null || list.isEmpty() ? new String[0] : list.split(",");
        int[] values = new int[parts.length];
        int count = 0;
        for (String part : parts) {
            try {
                values[count++] = Color.parseColor(part.trim());
            } catch (IllegalArgumentException ignored) {
                count--;
            }
        }
        return java.util.Arrays.copyOf(values, count);
    }

    private WinnerConfetti(Activity activity, String leaves, String seals, String highlight) {
        super(activity);
        this.leaves = colors(leaves);
        this.seals = colors(seals);
        int[] stroke = colors(highlight);
        this.highlight = stroke.length > 0 ? stroke[0] : 0xfff7d68c;
        density = getResources().getDisplayMetrics().density;
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        leaf.moveTo(-8, 4.5f);
        leaf.cubicTo(-5.6f, -3.7f, .5f, -1.9f, 8, -5);
        leaf.cubicTo(5.9f, 1.7f, .6f, 5.4f, -8, 4.5f);
        leaf.close();
        vein.moveTo(-8.8f, 5.5f);
        vein.quadTo(1.6f, 1.8f, 6.4f, -3.2f);
        stamp.moveTo(-2.6f, -.7f);
        stamp.lineTo(0, -3);
        stamp.lineTo(2.6f, -.7f);
        stamp.lineTo(0, 2.5f);
        stamp.close();
        Random random = new Random();
        for (int i = 0; i < chips.length; ++i) chips[i] = new Chip(random, i, this.leaves, this.seals);
    }

    public static WinnerConfetti showIn(Activity activity) {
        return showIn(activity, "#B87D3B,#E0B063,#F7D69C,#8F592E", "#783645,#38614D", "#F7D68C");
    }

    /** Comma-separated #RRGGBB lists for the laurel leaves and seals, and one highlight stroke colour. */
    public static WinnerConfetti showIn(Activity activity, String leaves, String seals, String highlight) {
        ViewGroup decor = (ViewGroup) activity.getWindow().getDecorView();
        WinnerConfetti effect = new WinnerConfetti(activity, leaves, seals, highlight);
        if (effect.leaves.length == 0 && effect.seals.length == 0) return null;
        decor.addView(effect, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                                                        ViewGroup.LayoutParams.MATCH_PARENT));
        effect.postDelayed(effect::dismiss, 3200);
        return effect;
    }

    public void dismiss() {
        if (getParent() instanceof ViewGroup) ((ViewGroup) getParent()).removeView(this);
    }

    @Override protected void onDraw(Canvas canvas) {
        float elapsed = (SystemClock.uptimeMillis() - start) / 1000f;
        for (Chip chip : chips) {
            float t = elapsed - chip.delay;
            if (t < 0 || t >= 2.6f) continue;
            float x = chip.x * getWidth() + density * (chip.drift * t + 12 * (float) Math.sin(chip.sway + t * 5));
            float y = getHeight() + density * (-chip.speed * t + 220 * t * t);
            if (y > getHeight() + 12 * density) continue;
            float scale = density * chip.size;
            float turn = .2f + .8f * Math.abs((float) Math.cos(chip.sway + t * 7));
            int alpha = (int) (246 * Math.min(1, (2.6f - t) / .6f));
            canvas.save();
            canvas.translate(x, y);
            canvas.rotate(chip.spin * t + 60 * chip.sway);
            canvas.scale(scale * turn, scale);
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(chip.color);
            paint.setAlpha(alpha);
            if (chip.seal) canvas.drawCircle(0, 0, 6, paint);
            else canvas.drawPath(leaf, paint);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(.85f);
            paint.setColor(highlight);
            paint.setAlpha(alpha);
            if (chip.seal) {
                canvas.drawCircle(0, 0, 4.4f, paint);
                canvas.drawPath(stamp, paint);
            } else {
                canvas.drawPath(vein, paint);
            }
            canvas.restore();
        }
        if (elapsed < 3.2f) postInvalidateOnAnimation();
    }
}
