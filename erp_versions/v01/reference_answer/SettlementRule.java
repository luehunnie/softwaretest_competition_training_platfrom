public final class SettlementRule {
    public static int amount(int qty, int priceCents, int discountCents) {
        if (qty < 1 || qty > 100 || priceCents < 1 || priceCents > 100000) {
            throw new IllegalArgumentException();
        }
        int gross = qty * priceCents;
        if (discountCents < 0 || discountCents > gross) {
            throw new IllegalArgumentException();
        }
        int promotion = gross >= 50000 ? (gross * 5 + 50) / 100 : 0;
        return Math.max(0, gross - promotion - discountCents);
    }
}
