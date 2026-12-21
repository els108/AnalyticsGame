package shooter.analytics;

import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.sql.Connection;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;

final class TrinoAnalytics {
    private static final String DEMO_CUTOFF = "TIMESTAMP '2026-09-29 00:00:00 UTC'";
    private static final String CATALOG_CUTOFF = """
            SELECT with_timezone(CAST(date_add('day', 1, max(dt)) AS TIMESTAMP), 'UTC')
             FROM lake.shooter.dim_calendar""";
    private static final List<String> MART_COLUMNS = List.of(
            "sessions_cnt", "playtime_sec", "matches_cnt", "kills", "deaths", "wins", "revenue_usd"
    );

    private final Connection connection;
    private final Path sql;
    private final Path reports;

    TrinoAnalytics(Connection connection, Path sql, Path reports) {
        this.connection = connection;
        this.sql = sql;
        this.reports = reports;
    }

    private String read(String name) throws IOException {
        return Files.readString(sql.resolve(name), StandardCharsets.UTF_8).strip().replaceFirst(";\\s*$", "");
    }

    private String martSelect() throws IOException {
        String explain = read("08_explain_three_joins.sql");
        String prefix = "EXPLAIN ANALYZE";
        int start = explain.indexOf(prefix);
        if (start < 0 || !explain.contains(DEMO_CUTOFF)) {
            throw new IllegalStateException("Could not locate the daily-mart query and its cutoff");
        }
        // Scope the reports to the current dataset. The reference EXPLAIN keeps its fixed cutoff.
        return explain.substring(start + prefix.length()).strip().replace("VALUES " + DEMO_CUTOFF, CATALOG_CUTOFF);
    }

    void aggregate() throws IOException, SQLException {
        csv(martSelect(), "agg_user_daily.csv");
    }

    void metrics() throws IOException, SQLException {
        csv(read("03_daily.sql"), "daily_metrics.csv");
        csv(read("04_retention.sql"), "retention.csv");
        csv(read("05_monetization.sql"), "cohort_monetization.csv");
        csv(read("06_churn.sql"), "fixed_age_churn.csv");
    }

    void explain() throws IOException, SQLException {
        try (var statement = connection.createStatement();
             var result = statement.executeQuery(read("08_explain_three_joins.sql"))) {
            if (!result.next()) {
                throw new IllegalStateException("Trino returned no execution plan");
            }
            Files.createDirectories(reports);
            Files.writeString(reports.resolve("trino-explain.txt"), result.getString(1), StandardCharsets.UTF_8);
            System.out.println("Wrote " + reports.resolve("trino-explain.txt"));
        }
    }

    void validate() throws IOException, SQLException {
        long bytes = 0;
        try (var statement = connection.createStatement()) {
            for (String table : Main.TABLES) {
                try (var rows = statement.executeQuery(
                        "SELECT coalesce(sum(record_count), 0), coalesce(sum(file_size_in_bytes), 0) " +
                                "FROM lake.shooter.\"" + table + "$files\" WHERE content = 0")) {
                    rows.next();
                    long count = rows.getLong(1);
                    if (count < 1) {
                        throw new IllegalStateException("Empty table: " + table);
                    }
                    bytes += rows.getLong(2);
                    System.out.printf("%s: %d rows%n", table, count);
                }
            }
            long minimum = Long.parseLong(Main.setting("LAKE_MIN_BYTES", "0"));
            if (bytes < minimum) {
                throw new IllegalStateException("Expected at least " + minimum + " bytes; found " + bytes);
            }
            String different = String.join(" OR ", MART_COLUMNS.stream()
                    .map(column -> "c." + column + " IS DISTINCT FROM m." + column).toList());
            String comparison = """
                    WITH computed AS (%s)
                    SELECT count(*), count_if(c.user_id IS NULL OR m.user_id IS NULL OR %s),
                           (SELECT count(*) FROM lake.shooter.agg_user_daily),
                           (SELECT count(*) FROM (SELECT dt,user_id
                            FROM lake.shooter.agg_user_daily GROUP BY dt,user_id HAVING count(*) > 1))
                    FROM computed c
                    FULL OUTER JOIN lake.shooter.agg_user_daily m ON c.dt=m.dt AND c.user_id=m.user_id
                    """.formatted(martSelect(), different);
            try (var rows = statement.executeQuery(comparison)) {
                rows.next();
                if (rows.getLong(2) != 0 || rows.getLong(4) != 0 || rows.getLong(1) != rows.getLong(3)) {
                    throw new IllegalStateException("The saved daily mart differs from the computed aggregation");
                }
                System.out.printf("Validated %d player-days and %,d bytes of current Parquet files.%n",
                        rows.getLong(1), bytes);
            }
        }
    }

    private void csv(String query, String filename) throws IOException, SQLException {
        Files.createDirectories(reports);
        Path output = reports.resolve(filename);
        Path pending = Files.createTempFile(reports, filename, ".pending");
        long count = 0;
        try {
            try (var statement = connection.createStatement();
                 var rows = statement.executeQuery(query);
                 var writer = Files.newBufferedWriter(pending, StandardCharsets.UTF_8)) {
                int columns = rows.getMetaData().getColumnCount();
                writeRow(writer, rows, columns, true);
                while (rows.next()) {
                    writeRow(writer, rows, columns, false);
                    count++;
                }
            }
            Files.move(pending, output, StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(pending);
        }
        System.out.printf("Wrote %s (%d rows)%n", output, count);
    }

    private static void writeRow(BufferedWriter writer, ResultSet rows, int columns, boolean header)
            throws IOException, SQLException {
        for (int index = 1; index <= columns; index++) {
            if (index > 1) {
                writer.write(',');
            }
            String field = header ? rows.getMetaData().getColumnLabel(index) : rows.getString(index);
            if (field != null) {
                writer.write('"');
                writer.write(field.replace("\"", "\"\""));
                writer.write('"');
            }
        }
        writer.newLine();
    }
}
