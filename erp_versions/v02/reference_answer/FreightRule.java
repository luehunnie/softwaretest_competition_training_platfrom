public final class FreightRule {
    public static int fee(int grams, int zone, boolean remote) {
        if (grams < 1 || grams > 30000 || zone < 1 || zone > 3) {
            throw new IllegalArgumentException();
        }
        int extraUnits = (Math.max(0, grams - 1000) + 499) / 500;
        return 600 + (zone - 1) * 250 + extraUnits * 180 + (remote ? 550 : 0);
    }
}
