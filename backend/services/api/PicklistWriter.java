// One connection per private Writer process. Read only file URLs from the supervisor.
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import com.sun.star.beans.PropertyValue;
import com.sun.star.bridge.UnoUrlResolver;
import com.sun.star.comp.helper.Bootstrap;
import com.sun.star.document.MacroExecMode;
import com.sun.star.document.UpdateDocMode;
import com.sun.star.frame.XComponentLoader;
import com.sun.star.frame.XStorable;
import com.sun.star.lang.XComponent;
import com.sun.star.uno.UnoRuntime;
import com.sun.star.uno.XComponentContext;
import com.sun.star.util.XCloseable;

final class PicklistWriter {
    private static PropertyValue property(String name, Object value) {
        PropertyValue p = new PropertyValue();
        p.Name = name;
        p.Value = value;
        return p;
    }

    private static XComponentLoader connect(String name) throws Exception {
        XComponentContext local = Bootstrap.createInitialComponentContext(null);
        Object remote = UnoUrlResolver.create(local).resolve(
            "uno:pipe,name=" + name + ";urp;StarOffice.ComponentContext");
        XComponentContext context = UnoRuntime.queryInterface(XComponentContext.class, remote);
        Object desktop = context.getServiceManager().createInstanceWithContext(
            "com.sun.star.frame.Desktop", context);
        return UnoRuntime.queryInterface(XComponentLoader.class, desktop);
    }

    private static void export(XComponentLoader loader, String source, String target) throws Exception {
        PropertyValue[] options = {
            property("Hidden", true), property("ReadOnly", true),
            property("MacroExecutionMode", MacroExecMode.NEVER_EXECUTE),
            property("UpdateDocMode", UpdateDocMode.NO_UPDATE)
        };
        XComponent document = loader.loadComponentFromURL(source, "_blank", 0, options);
        if (document == null) throw new IllegalStateException("Cannot load picklist");
        try {
            PropertyValue[] filter = {
                property("UseLosslessCompression", true), property("ReduceImageResolution", false)
            };
            UnoRuntime.queryInterface(XStorable.class, document).storeToURL(target, new PropertyValue[] {
                property("FilterName", "writer_pdf_Export"), property("FilterData", filter)
            });
        } finally {
            UnoRuntime.queryInterface(XCloseable.class, document).close(true);
        }
    }

    public static void main(String[] args) {
        try {
            XComponentLoader loader = connect(args[0]);
            BufferedReader reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.US_ASCII));
            System.out.print("R");
            System.out.flush();
            String source;
            while ((source = reader.readLine()) != null) {
                try {
                    export(loader, source, reader.readLine());
                } catch (Exception failure) {
                    System.out.print("E");
                    System.out.flush();
                    break;
                }
                System.out.print("K");
                System.out.flush();
            }
            System.exit(0);
        } catch (Exception error) {
            System.exit(1);
        }
    }
}
