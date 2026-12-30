package app.phigrosautoplay;

import androidx.activity.ComponentActivity;
import android.app.AlertDialog;
import android.content.Intent;
import android.os.Bundle;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.util.Log;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.ArrayAdapter;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.ScrollView;
import android.graphics.drawable.ColorDrawable;
import android.widget.TextView;

import java.io.File;
import java.io.IOException;
import java.math.BigDecimal;
import java.text.DecimalFormatSymbols;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class OnlineChartActivity extends ComponentActivity {
    static final String CHART_PATH = "onlineChartPath";
    static final String CHART_NAME = "onlineChartName";
    private static final ExecutorService CATALOG_IO = Executors.newSingleThreadExecutor();
    private static final ExecutorService DOWNLOADS = Executors.newSingleThreadExecutor();
    private final MiuixButton[] difficulties = new MiuixButton[OnlineCharts.DIFFICULTIES.size()];
    private OnlineCharts charts;
    private AppUi ui;
    private OnlineCharts.Catalog catalog;
    private OnlineCharts.Song selected;
    private EditText search;
    private ListView songList;
    private ArrayAdapter<OnlineCharts.Song> songs;
    private TextView selection, status;
    private MiuixButton retry, filters;
    private int difficultyMask;
    private BigDecimal minimumRating, maximumRating;
    private boolean downloading;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        charts = new OnlineCharts(getFilesDir());
        ui = new AppUi(this);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setBackgroundColor(AppUi.BACKGROUND);
        page.setFocusableInTouchMode(true);
        ui.padForInsets(page, 16, 10, true);
        LinearLayout heading = new LinearLayout(this);
        MiuixButton back = ui.button("‹", this::finish);
        back.setContentDescription("返回");
        heading.addView(back, new LinearLayout.LayoutParams(ui.dp(46), -2));
        TextView titleText = ui.text("在线选谱", 27, AppUi.TEXT, true);
        titleText.setGravity(android.view.Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams titleSize = new LinearLayout.LayoutParams(0, -1, 1);
        titleSize.leftMargin = ui.dp(10);
        heading.addView(titleText, titleSize);
        ui.add(page, heading, 0);

        search = new EditText(this);
        search.setSingleLine(true);
        search.setInputType(InputType.TYPE_CLASS_TEXT);
        search.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        search.setHint("搜索曲名");
        search.setHintTextColor(AppUi.MUTED);
        search.setTextColor(AppUi.TEXT);
        search.setTextSize(16);
        search.setMinHeight(ui.dp(48));
        search.setPadding(ui.dp(14), 0, ui.dp(14), 0);
        search.setBackground(AppUi.shape(AppUi.INPUT, AppUi.LINE, ui.dp(18), 0));
        search.setOnEditorActionListener((view, action, event) -> {
            if (action != EditorInfo.IME_ACTION_SEARCH) return false;
            hideKeyboard();
            return true;
        });
        ui.add(page, search, 10);
        filters = ui.button("筛选谱面", this::showFilters);
        ui.add(page, filters, 8);

        status = ui.text("", 14, AppUi.MUTED, false);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(page, status, 8);
        retry = ui.button("重试", this::loadCatalog);
        retry.setVisibility(View.GONE);
        ui.add(page, retry, 8);

        songList = new ListView(this);
        songList.setBackground(AppUi.shape(AppUi.SURFACE, AppUi.LINE, ui.dp(20), 0));
        songList.setClipToOutline(true);
        songList.setDivider(new ColorDrawable(AppUi.LINE));
        songList.setDividerHeight(ui.dp(1));
        songList.setVerticalScrollBarEnabled(false);
        songs = new ArrayAdapter<>(this, android.R.layout.simple_list_item_2,
                android.R.id.text1, new ArrayList<>()) {
            @Override
            public View getView(int position, View convertView, ViewGroup parent) {
                View row = super.getView(position, convertView, parent);
                OnlineCharts.Song song = getItem(position);
                TextView title = row.findViewById(android.R.id.text1);
                title.setText(song.title);
                title.setTextColor(AppUi.TEXT);
                TextView composer = row.findViewById(android.R.id.text2);
                String details = song.composer;
                if (hasFilters()) {
                    int matches = matchingDifficulties(song);
                    List<String> labels = new ArrayList<>();
                    for (int index = 0; index < difficulties.length; index++) {
                        if ((matches & (1 << index)) != 0) {
                            labels.add(song.difficultyLabel(index).replace('\n', ' '));
                        }
                    }
                    String ratings = String.join(" / ", labels);
                    details = details.isEmpty() ? ratings : details + " · " + ratings;
                }
                composer.setText(details);
                composer.setTextColor(AppUi.MUTED);
                return row;
            }
        };
        songList.setAdapter(songs);
        songList.setOnItemClickListener((parent, view, position, id) -> {
            selected = songs.getItem(position);
            hideKeyboard();
            updateDifficulties();
        });
        page.addView(songList, new LinearLayout.LayoutParams(-1, 0, 1));

        LinearLayout options = ui.card();
        selection = ui.text("", 15, AppUi.TEXT, true);
        selection.setMaxLines(2);
        selection.setEllipsize(TextUtils.TruncateAt.END);
        selection.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(options, selection, 0);
        LinearLayout levels = new LinearLayout(this);
        levels.setBaselineAligned(false);
        for (int index = 0; index < difficulties.length; index++) {
            int difficulty = index;
            MiuixButton button = ui.button(OnlineCharts.DIFFICULTIES.get(index), () -> download(difficulty));
            ui.buttonStyle(button, AppUi.SELECTED, AppUi.SOFT_ACCENT);
            button.setPadding(0, 0, 0, 0);
            LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(
                    0, ui.dp(62), 1);
            size.leftMargin = index == 0 ? 0 : ui.dp(6);
            levels.addView(button, size);
            difficulties[index] = button;
        }
        ui.add(options, levels, 8);
        ui.add(page, options, 8);
        search.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) { }
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) {
                selected = null;
                updateSongs();
            }
            @Override public void afterTextChanged(Editable s) { }
        });
        setContentView(page);
        page.requestFocus();
        updateDifficulties();
        loadCatalog();
    }

    private void showFilters() {
        hideKeyboard();
        ScrollView scroll = new ScrollView(this);
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setFocusableInTouchMode(true);
        content.setPadding(ui.dp(24), ui.dp(12), ui.dp(24), ui.dp(4));
        scroll.addView(content);

        ui.add(content, ui.text("难度（不勾选即不限）", 15, AppUi.TEXT, true), 0);
        LinearLayout choices = new LinearLayout(this);
        CheckBox[] boxes = new CheckBox[difficulties.length];
        for (int index = 0; index < boxes.length; index++) {
            CheckBox box = new CheckBox(this);
            box.setText(OnlineCharts.DIFFICULTIES.get(index));
            box.setTextColor(AppUi.TEXT);
            box.setMinHeight(ui.dp(48));
            box.setChecked((difficultyMask & (1 << index)) != 0);
            ui.addEqual(choices, box, 0);
            boxes[index] = box;
        }
        ui.add(content, choices, 0);
        ui.add(content, ui.text("定数范围", 15, AppUi.TEXT, true), 8);
        LinearLayout range = new LinearLayout(this);
        EditText minimum = ratingInput("最低定数", minimumRating);
        EditText maximum = ratingInput("最高定数", maximumRating);
        ui.addEqual(range, minimum, 0);
        ui.addEqual(range, maximum, 8);
        ui.add(content, range, 4);
        content.requestFocus();

        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("筛选谱面")
                .setView(scroll)
                .setNegativeButton("取消", null)
                .setNeutralButton("清除", (ignored, button) -> applyFilters(0, null, null))
                .setPositiveButton("应用", null)
                .show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
            BigDecimal lower;
            BigDecimal upper;
            try {
                lower = readRating(minimum);
                upper = readRating(maximum);
            } catch (NumberFormatException e) {
                return;
            }
            if (lower != null && upper != null && lower.compareTo(upper) > 0) {
                maximum.setError("最高定数不能低于最低定数");
                maximum.requestFocus();
                return;
            }
            int mask = 0;
            for (int index = 0; index < boxes.length; index++) {
                if (boxes[index].isChecked()) mask |= 1 << index;
            }
            applyFilters(mask, lower, upper);
            dialog.dismiss();
        });
    }

    private EditText ratingInput(String hint, BigDecimal rating) {
        EditText field = new EditText(this);
        field.setSingleLine(true);
        field.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        field.setHint(hint);
        field.setHintTextColor(AppUi.MUTED);
        field.setTextColor(AppUi.TEXT);
        field.setTextSize(16);
        if (rating != null) {
            char separator = DecimalFormatSymbols.getInstance().getDecimalSeparator();
            field.setText(rating.toPlainString().replace('.', separator));
        }
        return field;
    }

    private static BigDecimal readRating(EditText field) {
        char separator = DecimalFormatSymbols.getInstance().getDecimalSeparator();
        String value = field.getText().toString().trim().replace(separator, '.').replace(',', '.');
        if (value.isEmpty()) return null;
        try {
            BigDecimal rating = new BigDecimal(value);
            if (rating.signum() < 0) throw new NumberFormatException();
            return rating;
        } catch (NumberFormatException e) {
            field.setError("请输入有效的非负定数");
            field.requestFocus();
            throw e;
        }
    }

    private void applyFilters(int mask, BigDecimal minimum, BigDecimal maximum) {
        difficultyMask = mask;
        minimumRating = minimum;
        maximumRating = maximum;
        List<String> summary = new ArrayList<>();
        List<String> levels = new ArrayList<>();
        for (int index = 0; index < difficulties.length; index++) {
            if ((mask & (1 << index)) != 0) levels.add(OnlineCharts.DIFFICULTIES.get(index));
        }
        if (!levels.isEmpty()) summary.add(String.join("/", levels));
        if (minimum != null && maximum != null) {
            summary.add(minimum.compareTo(maximum) == 0 ? minimum.toPlainString()
                    : minimum.toPlainString() + "–" + maximum.toPlainString());
        } else if (minimum != null) {
            summary.add("≥" + minimum.toPlainString());
        } else if (maximum != null) {
            summary.add("≤" + maximum.toPlainString());
        }
        filters.setText(summary.isEmpty() ? "筛选谱面" : "筛选 · " + String.join(" · ", summary));
        updateSongs();
    }

    private boolean hasFilters() {
        return difficultyMask != 0 || minimumRating != null || maximumRating != null;
    }

    private int matchingDifficulties(OnlineCharts.Song song) {
        return song.matchingDifficulties(difficultyMask, minimumRating, maximumRating);
    }

    private void loadCatalog() {
        retry.setVisibility(View.GONE);
        setStatus("正在刷新在线曲库…");
        CATALOG_IO.execute(() -> {
            try {
                OnlineCharts.Catalog available = charts.fetchCatalog();
                runOnUiThread(() -> showCatalog(available));
            } catch (IOException e) {
                Log.w("PhigrosAutoplay", "Could not load the online chart catalog", e);
                OnlineCharts.Catalog cached = null;
                try {
                    cached = charts.cachedCatalog();
                } catch (IOException cacheError) {
                    Log.w("PhigrosAutoplay", "Unreadable chart catalog", cacheError);
                }
                if (cached != null) {
                    OnlineCharts.Catalog available = cached;
                    runOnUiThread(() -> showCatalog(available));
                }
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    setStatus("无法刷新在线曲库，请检查网络后重试。");
                    retry.setVisibility(View.VISIBLE);
                });
            }
        });
    }

    private void showCatalog(OnlineCharts.Catalog available) {
        if (isFinishing() || isDestroyed()) return;
        if (selected != null) {
            String previous = selected.id;
            selected = null;
            for (OnlineCharts.Song song : available.songs) {
                if (song.id.equals(previous)) {
                    selected = song;
                    break;
                }
            }
        }
        catalog = available;
        updateSongs();
    }

    private void updateSongs() {
        if (catalog == null) return;
        if (selected != null && matchingDifficulties(selected) == 0) selected = null;
        String query = search.getText().toString().trim().toLowerCase(Locale.ROOT);
        List<OnlineCharts.Song> matches = new ArrayList<>();
        for (OnlineCharts.Song song : catalog.songs) {
            boolean matchesSearch = song.title.toLowerCase(Locale.ROOT).contains(query)
                    || song.composer.toLowerCase(Locale.ROOT).contains(query);
            if (matchesSearch && matchingDifficulties(song) != 0) matches.add(song);
        }
        songs.setNotifyOnChange(false);
        songs.clear();
        songs.addAll(matches);
        songs.notifyDataSetChanged();
        songList.setSelection(0);
        if (!downloading) setStatus(matches.isEmpty() ? "没有找到匹配的曲目。" : null);
        updateDifficulties();
    }

    private void updateDifficulties() {
        selection.setText(selected == null ? "选择曲目后可下载谱面" : selected.title);
        int matches = selected == null ? 0 : matchingDifficulties(selected);
        for (int index = 0; index < difficulties.length; index++) {
            MiuixButton button = difficulties[index];
            boolean available = (matches & (1 << index)) != 0;
            String label = OnlineCharts.DIFFICULTIES.get(index);
            String difficultyText = selected == null ? label : selected.difficultyLabel(index);
            button.setText(difficultyText.contains("\n") ? difficultyText : difficultyText + "\n—");
            String description = button.getText().toString().replace('\n', ' ');
            button.setContentDescription(available ? description : description + " 不可选");
            button.setEnabled(available && !downloading);
        }
    }

    private void download(int difficulty) {
        if (downloading || selected == null || (matchingDifficulties(selected) & (1 << difficulty)) == 0) return;
        hideKeyboard();
        OnlineCharts.Song song = selected;
        OnlineCharts.Catalog snapshot = catalog;
        String name = song.title + " · " + OnlineCharts.DIFFICULTIES.get(difficulty);
        downloading = true;
        search.setEnabled(false);
        filters.setEnabled(false);
        songList.setEnabled(false);
        updateDifficulties();
        setStatus("正在读取 " + name + " 谱面…");
        DOWNLOADS.execute(() -> {
            try {
                File file = charts.download(snapshot, song, difficulty);
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    setResult(RESULT_OK, new Intent().putExtra(CHART_PATH, file.getPath()).putExtra(CHART_NAME, name));
                    finish();
                });
            } catch (IOException e) {
                Log.w("PhigrosAutoplay", "Could not download chart", e);
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    downloading = false;
                    search.setEnabled(true);
                    filters.setEnabled(true);
                    songList.setEnabled(true);
                    updateDifficulties();
                    setStatus("无法下载 " + name + "，请检查网络后再点一次难度。");
                });
            }
        });
    }

    private void hideKeyboard() {
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(search.getWindowToken(), 0);
        search.clearFocus();
    }

    private void setStatus(String text) {
        status.setText(text);
        status.setVisibility(text == null ? View.GONE : View.VISIBLE);
    }
}
