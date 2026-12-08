public final class RefundCalcRule {
    public static int refundableCents(int paidCents, int totalUnits, int returnedUnits, int restockFeeCents) {
        if (paidCents < 1 || paidCents > 2000000 || totalUnits < 1 || totalUnits > 200
                || returnedUnits < 0 || returnedUnits > totalUnits || restockFeeCents < 0 || restockFeeCents > paidCents) {
            throw new IllegalArgumentException();
        }
        if (returnedUnits == totalUnits) {
            return paidCents;
        }
        return Math.max(0, paidCents * returnedUnits / totalUnits - restockFeeCents);
    }
}
