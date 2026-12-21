package shooter.analytics;

import org.apache.iceberg.catalog.Namespace;
import org.apache.iceberg.catalog.TableIdentifier;
import org.apache.iceberg.rest.RESTCatalog;

import java.io.IOException;
import java.util.List;
import java.util.Map;

final class IcebergInspector {
    private IcebergInspector() {}

    static void inspect(List<String> names) throws IOException {
        try (var catalog = new RESTCatalog()) {
            catalog.initialize("lake", Map.of(
                    "uri", Main.setting("ICEBERG_REST_URI", "http://iceberg-rest:8181"),
                    "warehouse", "s3://warehouse/",
                    "io-impl", "org.apache.iceberg.aws.s3.S3FileIO",
                    "s3.endpoint", Main.setting("ICEBERG_S3_ENDPOINT", "http://minio:9000"),
                    "s3.path-style-access", "true",
                    "client.region", Main.setting("AWS_REGION", "us-east-1")
            ));
            for (String name : names) {
                var table = catalog.loadTable(TableIdentifier.of(Namespace.of("shooter"), name));
                var snapshot = table.currentSnapshot();
                if (snapshot == null) {
                    throw new IllegalStateException("No snapshot for " + name);
                }
                long bytes = 0;
                long records = 0;
                int files = 0;
                try (var tasks = table.newScan().useSnapshot(snapshot.snapshotId()).planFiles()) {
                    for (var task : tasks) {
                        var file = task.file();
                        bytes += file.fileSizeInBytes();
                        records += file.recordCount();
                        files++;
                    }
                }
                System.out.printf("%s: snapshot=%d files=%d rows=%d bytes=%d partition=%s%n",
                        name, snapshot.snapshotId(), files, records, bytes, table.spec().fields());
                System.out.println("  manifest list: " + snapshot.manifestListLocation());
            }
        }
    }
}
