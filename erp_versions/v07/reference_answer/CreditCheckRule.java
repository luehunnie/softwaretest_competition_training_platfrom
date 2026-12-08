public final class CreditCheckRule {
    public static boolean canApprove(int creditLimitCents, int committedCents, int orderCents, int overdueDays) {
        if (creditLimitCents < 0 || creditLimitCents > 10000000 || committedCents < 0 || committedCents > 10000000
                || orderCents < 1 || orderCents > 10000000 || overdueDays < 0 || overdueDays > 365) {
            throw new IllegalArgumentException();
        }
        return overdueDays <= 3 && committedCents + orderCents <= creditLimitCents;
    }
}
