public final class TransferQuotaRule {
    public static int maxTransfer(int stock, int reserved, int safetyStock, int destinationFree, int packSize) {
        if (stock < 0 || stock > 100000 || reserved < 0 || reserved > 100000 || safetyStock < 0 || safetyStock > 100000
                || destinationFree < 0 || destinationFree > 100000 || packSize < 1 || packSize > 100) {
            throw new IllegalArgumentException();
        }
        int available = Math.max(0, stock - reserved - safetyStock);
        return Math.min(available, destinationFree) / packSize * packSize;
    }
}
