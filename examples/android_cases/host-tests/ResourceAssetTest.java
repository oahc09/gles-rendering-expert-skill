package org.example.gleslab.resourceswitch;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

public final class ResourceAssetTest {
    public static void main(String[] args) throws IOException {
        Path assets = Path.of(args[0]);
        check(assets, "amber", new int[]{227, 52, 75, 255});
        check(assets, "blue", new int[]{36, 120, 230, 255});
        reject(assets, "bad", "invalid RGBA run");
        reject(assets, "large", "decoded byte budget");
        System.out.println("PASS: G04 fixture decode, malformed input, allocation limit");
    }

    private static void check(Path assets, String name, int[] expected) throws IOException {
        ResourceAsset actual = load(assets, name);
        if (actual.width() != 8 || actual.height() != 8 || actual.rgba().length != 256) {
            throw new AssertionError("dimensions: " + name);
        }
        for (int i = 0; i < actual.rgba().length; i++) {
            if ((actual.rgba()[i] & 255) != expected[i % 4]) throw new AssertionError("RGBA: " + name);
        }
    }

    private static void reject(Path assets, String name, String message) throws IOException {
        try {
            load(assets, name);
        } catch (IOException error) {
            if (!message.equals(error.getMessage())) throw error;
            return;
        }
        throw new AssertionError("Accepted negative fixture " + name);
    }

    private static ResourceAsset load(Path assets, String name) throws IOException {
        return ResourceAsset.decode(ResourceAsset.parse(Files.readAllBytes(assets.resolve(name + ".rgba"))));
    }
}
