package shooter.analytics;

import java.nio.file.Path;
import java.sql.DriverManager;
import java.util.List;

public final class Main {
    static final List<String> TABLES = List.of(
            "dim_users", "dim_calendar", "fact_sessions", "fact_events",
            "fact_matches", "fact_match_players", "fact_payments", "agg_user_daily"
    );

    private Main() {}

    static String setting(String name, String fallback) {
        return System.getenv().getOrDefault(name, fallback);
    }

    public static void main(String[] args) throws Exception {
        String command = args.length == 0 ? "all" : args[0];
        if (command.equals("help")) {
            System.out.println("Usage: analytics [all|aggregate|metrics|validate|inspect [table]|explain]");
            return;
        }
        if (command.equals("inspect")) {
            if (args.length > 2 || (args.length == 2 && !TABLES.contains(args[1]))) {
                throw new IllegalArgumentException("Expected an Iceberg table in lake.shooter: " + TABLES);
            }
            IcebergInspector.inspect(args.length == 2 ? List.of(args[1]) : TABLES);
            return;
        }
        if (args.length > 1 || !List.of("all", "aggregate", "metrics", "validate", "explain").contains(command)) {
            throw new IllegalArgumentException("Unknown command. Run with help.");
        }
        String jdbcUrl = setting("TRINO_JDBC_URL", "jdbc:trino://trino:8080/lake/shooter");
        String user = setting("TRINO_USER", "shooter-java");
        Path sql = Path.of(setting("LAKE_SQL_DIR", "/app/sql"));
        Path reports = Path.of(setting("LAKE_JAVA_REPORTS", "/reports"));
        try (var connection = DriverManager.getConnection(jdbcUrl, user, null)) {
            var analytics = new TrinoAnalytics(connection, sql, reports);
            switch (command) {
                case "aggregate" -> analytics.aggregate();
                case "metrics" -> analytics.metrics();
                case "validate" -> analytics.validate();
                case "explain" -> analytics.explain();
                case "all" -> {
                    analytics.validate();
                    analytics.aggregate();
                    analytics.metrics();
                    IcebergInspector.inspect(TABLES);
                }
                default -> throw new IllegalStateException(command);
            }
        }
    }
}
