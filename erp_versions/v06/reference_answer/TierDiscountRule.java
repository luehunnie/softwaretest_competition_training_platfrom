public final class TierDiscountRule {
    public static int rebateCents(int basketCents, boolean member) {
        if (basketCents < 0 || basketCents > 10000000) {
            throw new IllegalArgumentException();
        }
        int eligible = Math.max(0, basketCents - 10000);
        int weighted = Math.min(eligible, 20000) * 3 + Math.max(0, eligible - 20000) * 7;
        if (member) {
            weighted += eligible;
        }
        return (weighted + 50) / 100;
    }
}
