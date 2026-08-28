import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.StandardProtocolFamily;
import java.net.UnixDomainSocketAddress;
import java.nio.channels.Channels;
import java.nio.channels.ServerSocketChannel;
import java.nio.channels.SocketChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.HexFormat;
import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

public final class NuSidecarProbe {
    private static final Path SOCKET = Path.of("/run/topic2html/nu.sock");
    private static final Path JAR = Path.of("/opt/java/openjdk/vnu.jar");

    public static void main(String[] args) throws Exception {
        if (args.length != 1) {
            throw new IllegalArgumentException("expected server or client");
        }
        if ("server".equals(args[0])) {
            serve();
            return;
        }
        if ("client".equals(args[0])) {
            exercise();
            return;
        }
        throw new IllegalArgumentException("unknown mode");
    }

    private static void serve() throws Exception {
        Files.deleteIfExists(SOCKET);
        try (var server = ServerSocketChannel.open(StandardProtocolFamily.UNIX);
             var pool = Executors.newFixedThreadPool(2)) {
            server.bind(UnixDomainSocketAddress.of(SOCKET));
            System.out.println("ready");
            System.out.flush();
            while (true) {
                var channel = server.accept();
                pool.submit(() -> handle(channel));
            }
        }
    }

    private static void handle(SocketChannel channel) {
        try (channel;
             var input = new DataInputStream(Channels.newInputStream(channel));
             var output = new DataOutputStream(Channels.newOutputStream(channel))) {
            var command = input.readUTF();
            var result = switch (command) {
                case "check" -> check(input.readNBytes(input.readInt()));
                case "egress" -> egress();
                case "timeout" -> timeout();
                default -> "unknown-command";
            };
            output.writeUTF(result);
            output.flush();
        } catch (Exception exception) {
            exception.printStackTrace(System.err);
            throw new RuntimeException(exception);
        }
    }

    private static String check(byte[] html) throws Exception {
        var start = System.nanoTime();
        var process = new ProcessBuilder(List.of(
                "java", "-Xmx256m", "-jar", JAR.toString(),
                "--format", "json", "--errors-only", "--stdout", "--no-langdetect", "-"
        )).start();
        try (var stdin = process.getOutputStream()) {
            new ByteArrayInputStream(html).transferTo(stdin);
        }
        if (!process.waitFor(5, TimeUnit.SECONDS)) {
            process.destroyForcibly();
            process.waitFor();
            return "check timeout=true reaped=true";
        }
        var stdout = process.getInputStream().readAllBytes();
        var stderr = process.getErrorStream().readAllBytes();
        return "check exit=" + process.exitValue()
                + " input_bytes=" + html.length
                + " stdout_sha256=" + sha256(stdout)
                + " stderr_bytes=" + stderr.length
                + " duration_ms=" + Duration.ofNanos(System.nanoTime() - start).toMillis();
    }

    private static String egress() {
        try (var socket = new Socket()) {
            socket.connect(new InetSocketAddress("1.1.1.1", 53), 500);
            return "egress=reachable";
        } catch (Exception exception) {
            return "egress=blocked exception=" + exception.getClass().getSimpleName();
        }
    }

    private static String timeout() throws Exception {
        var process = new ProcessBuilder("sh", "-c", "sleep 30").start();
        if (!process.waitFor(100, TimeUnit.MILLISECONDS)) {
            process.destroyForcibly();
        }
        process.waitFor();
        return "timeout killed=true reaped=true";
    }

    private static void exercise() throws Exception {
        var unit = "<p>x</p>";
        var body = unit.repeat((1024 * 1024 - 90) / unit.length());
        var html = ("<!doctype html><html lang=\"en\"><head><title>x</title></head><body>" + body + "</body></html>")
                .getBytes(StandardCharsets.UTF_8);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var first = pool.submit(() -> request("check", html));
            var second = pool.submit(() -> request("check", html));
            System.out.println(first.get());
            System.out.println(second.get());
        }
        System.out.println(request("egress", null));
        System.out.println(request("timeout", null));
    }

    private static String request(String command, byte[] payload) throws Exception {
        try (var channel = SocketChannel.open(StandardProtocolFamily.UNIX)) {
            channel.connect(UnixDomainSocketAddress.of(SOCKET));
            try (var output = new DataOutputStream(Channels.newOutputStream(channel));
                 var input = new DataInputStream(Channels.newInputStream(channel))) {
                output.writeUTF(command);
                if (payload != null) {
                    output.writeInt(payload.length);
                    output.write(payload);
                }
                output.flush();
                return input.readUTF();
            }
        }
    }

    private static String sha256(byte[] value) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value));
    }
}
