import java.lang.reflect.Field;
import java.util.Map;
import org.apache.iceberg.aws.s3.S3FileIO;
import org.apache.iceberg.inmemory.InMemoryCatalog;

/** Keeps the namespace index in memory while publishing Iceberg metadata to S3. */
public final class ObjectStoreCatalog extends InMemoryCatalog {
    @Override
    public void initialize(String name, Map<String, String> properties) {
        super.initialize(name, properties);
        S3FileIO objectStore = new S3FileIO();
        objectStore.initialize(properties);
        // Iceberg 1.6 hardcodes InMemoryFileIO. Keep this adapter tied to its pinned image.
        try {
            Field fileIO = InMemoryCatalog.class.getDeclaredField("io");
            fileIO.setAccessible(true);
            fileIO.set(this, objectStore);
        } catch (ReflectiveOperationException e) {
            objectStore.close();
            throw new IllegalStateException("Incompatible Iceberg REST fixture", e);
        }
    }
}
