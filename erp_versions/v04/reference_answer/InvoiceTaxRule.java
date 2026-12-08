public final class InvoiceTaxRule {
    public static int taxCents(int netCents, int rateBasisPoints) {
        if (netCents < 0 || netCents > 200000000
                || (rateBasisPoints != 0 && rateBasisPoints != 600 && rateBasisPoints != 1300)) {
            throw new IllegalArgumentException();
        }
        return (int) ((netCents * (long) rateBasisPoints + 5000) / 10000);
    }
}
