package app.phigrosautoplay;

import android.util.JsonReader;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

final class OnlineCharts {
    static final List<String> DIFFICULTIES = Collections.unmodifiableList(Arrays.asList("EZ", "HD", "IN", "AT"));
    private static final String[] SOURCES = {
            "https://raw.githubusercontent.com/7aGiven/Phigros_Resource/refs/heads/",
            "https://cdn.jsdelivr.net/gh/7aGiven/Phigros_Resource@"
    };
    private static final int MAX_CATALOG_BYTES = 1024 * 1024;
    private static final int MAX_CHART_BYTES = 32 * 1024 * 1024;
    private static final String CATALOG_SEPARATOR = "\u0000";
    private final File directory;
    private final File catalogFile;

    OnlineCharts(File filesDir) {
        directory = new File(filesDir, "online-charts");
        catalogFile = new File(directory, "catalog");
    }

    Catalog cachedCatalog() throws IOException {
        if (!catalogFile.isFile()) return null;
        String contents = new String(Files.readAllBytes(catalogFile.toPath()), StandardCharsets.UTF_8);
        String[] sections = contents.split(CATALOG_SEPARATOR, -1);
        if (sections.length != 3) throw new IOException("Invalid cached catalog");
        return parseCatalog(sections[0], sections[1], sections[2]);
    }

    Catalog fetchCatalog() throws IOException {
        String version = fetchText("info/version.txt").trim();
        String info = fetchText("info/info.tsv");
        String difficulties = fetchText("info/difficulty.tsv");
        Catalog catalog = parseCatalog(version, info, difficulties);
        ensureDirectory();
        File temporary = File.createTempFile("catalog-", ".tmp", directory);
        try {
            String contents = String.join(CATALOG_SEPARATOR, version, info, difficulties);
            Files.write(temporary.toPath(), contents.getBytes(StandardCharsets.UTF_8));
            replace(temporary, catalogFile);
            return catalog;
        } finally {
            temporary.delete();
        }
    }

    File download(Catalog catalog, Song song, int difficulty) throws IOException {
        if (!song.hasChart(difficulty)) throw new IOException("Difficulty unavailable");
        String level = DIFFICULTIES.get(difficulty);
        String chartKey = UUID.nameUUIDFromBytes((song.id + "/" + level).getBytes(StandardCharsets.UTF_8)).toString();
        String versionKey = UUID.nameUUIDFromBytes(catalog.version.getBytes(StandardCharsets.UTF_8)).toString();
        File saved = new File(directory, chartKey + "-" + versionKey + ".json");
        if (saved.isFile()) return saved;

        String folder = URLEncoder.encode(song.id + ".0", StandardCharsets.UTF_8.name()).replace("+", "%20");
        String path = "chart/" + folder + "/" + level + ".json";
        ensureDirectory();
        File temporary = File.createTempFile("chart-", ".tmp", directory);
        try {
            IOException failure = null;
            for (String source : SOURCES) {
                try {
                    try (OutputStream output = Files.newOutputStream(temporary.toPath())) {
                        transfer(source + path, output, MAX_CHART_BYTES);
                    }
                    checkChart(temporary);
                    replace(temporary, saved);
                    return saved;
                } catch (IOException e) {
                    failure = e;
                }
            }
            throw new IOException("Could not download " + level + ".json", failure);
        } finally {
            temporary.delete();
        }
    }

    private static Catalog parseCatalog(String version, String info, String difficulties) throws IOException {
        if (version.isEmpty() || version.length() > 80) throw new IOException("Invalid resource version");
        Map<String, String[]> ratings = new HashMap<>();
        for (String line : difficulties.split("\n")) {
            String[] columns = line.split("\t", -1);
            if (columns.length < 2) continue;
            String[] levels = new String[DIFFICULTIES.size()];
            for (int index = 0; index < levels.length; index++) {
                levels[index] = index + 1 < columns.length ? columns[index + 1].trim() : "";
            }
            ratings.put(columns[0].trim(), levels);
        }

        List<Song> songs = new ArrayList<>();
        for (String line : info.split("\n")) {
            String[] columns = line.split("\t", -1);
            if (columns.length < 2) continue;
            String id = columns[0].trim();
            String title = columns[1].trim();
            String[] levels = ratings.get(id);
            if (id.isEmpty() || id.contains("/") || id.contains("\\") || title.isEmpty() || levels == null) continue;
            String composer = columns.length > 2 ? columns[2].trim() : "";
            Song song = new Song(id, title, composer, levels);
            if (song.hasCharts()) songs.add(song);
        }
        if (songs.isEmpty()) throw new IOException("Empty online catalog");
        songs.sort(Comparator.comparing(song -> song.title, String.CASE_INSENSITIVE_ORDER));
        return new Catalog(version, songs);
    }

    private static String fetchText(String path) throws IOException {
        IOException failure = null;
        for (String source : SOURCES) {
            try {
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                transfer(source + path + "?" + System.currentTimeMillis(), bytes, MAX_CATALOG_BYTES);
                return new String(bytes.toByteArray(), StandardCharsets.UTF_8);
            } catch (IOException e) {
                failure = e;
            }
        }
        throw new IOException(path, failure);
    }

    private static void transfer(String url, OutputStream output, int limit) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setConnectTimeout(8000);
        connection.setReadTimeout(15000);
        try {
            int status = connection.getResponseCode();
            if (status != HttpURLConnection.HTTP_OK) throw new IOException("HTTP " + status);
            if (connection.getContentLengthLong() > limit) throw new IOException("Resource too large");
            try (InputStream input = connection.getInputStream()) {
                byte[] buffer = new byte[65536];
                int total = 0;
                int count;
                while ((count = input.read(buffer)) != -1) {
                    total += count;
                    if (total > limit) throw new IOException("Resource too large");
                    output.write(buffer, 0, count);
                }
            }
        } finally {
            connection.disconnect();
        }
    }

    private static void checkChart(File file) throws IOException {
        boolean hasVersion = false;
        boolean hasLines = false;
        try (JsonReader reader = new JsonReader(Files.newBufferedReader(file.toPath(), StandardCharsets.UTF_8))) {
            reader.beginObject();
            while (reader.hasNext()) {
                switch (reader.nextName()) {
                    case "formatVersion":
                        int version = reader.nextInt();
                        hasVersion = version >= 1 && version <= 3;
                        break;
                    case "judgeLineList":
                        reader.beginArray();
                        hasLines = reader.hasNext();
                        while (reader.hasNext()) reader.skipValue();
                        reader.endArray();
                        break;
                    default:
                        reader.skipValue();
                }
            }
            reader.endObject();
            if (reader.peek() != android.util.JsonToken.END_DOCUMENT || !hasVersion || !hasLines) {
                throw new IOException("Unsupported Phigros chart");
            }
        } catch (IllegalStateException | NumberFormatException e) {
            throw new IOException("Invalid chart JSON", e);
        }
    }

    private void ensureDirectory() throws IOException {
        if (!directory.isDirectory() && !directory.mkdirs() && !directory.isDirectory()) {
            throw new IOException("Could not create online chart directory");
        }
    }

    private static void replace(File source, File destination) throws IOException {
        Files.move(source.toPath(), destination.toPath(),
                StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
    }

    static final class Catalog {
        final String version;
        final List<Song> songs;

        Catalog(String version, List<Song> songs) {
            this.version = version;
            this.songs = songs;
        }
    }

    static final class Song {
        final String id, title, composer;
        private final String[] levels;
        private final BigDecimal[] ratings;

        Song(String id, String title, String composer, String[] levels) {
            this.id = id;
            this.title = title;
            this.composer = composer;
            this.levels = levels;
            ratings = new BigDecimal[levels.length];
            for (int index = 0; index < levels.length; index++) {
                if (levels[index].isEmpty()) continue;
                try {
                    ratings[index] = new BigDecimal(levels[index]);
                } catch (NumberFormatException ignored) {
                    // 未标数值的谱面仍可按难度查找。
                }
            }
        }

        boolean hasChart(int difficulty) {
            return !levels[difficulty].isEmpty();
        }

        private boolean hasCharts() {
            for (String level : levels) {
                if (!level.isEmpty()) return true;
            }
            return false;
        }

        String difficultyLabel(int difficulty) {
            String label = DIFFICULTIES.get(difficulty);
            return hasChart(difficulty) ? label + "\n" + levels[difficulty] : label;
        }

        int matchingDifficulties(int difficultyMask, BigDecimal minimum, BigDecimal maximum) {
            int matches = 0;
            for (int index = 0; index < levels.length; index++) {
                int bit = 1 << index;
                if (!hasChart(index) || (difficultyMask != 0 && (difficultyMask & bit) == 0)) continue;
                BigDecimal rating = ratings[index];
                if (minimum != null && (rating == null || rating.compareTo(minimum) < 0)) continue;
                if (maximum != null && (rating == null || rating.compareTo(maximum) > 0)) continue;
                matches |= bit;
            }
            return matches;
        }
    }
}
