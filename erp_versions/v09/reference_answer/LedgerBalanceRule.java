public final class LedgerBalanceRule {
    public static long balance(int openingCents, int[] signedMovements) {
        if (openingCents < 0 || openingCents > 1000000000 || signedMovements == null || signedMovements.length > 100) {
            throw new IllegalArgumentException();
        }
        long balance = openingCents;
        for (int movement : signedMovements) {
            if (movement < -1000000000 || movement > 1000000000) {
                throw new IllegalArgumentException();
            }
            balance += movement;
            if (balance < 0) {
                throw new IllegalArgumentException();
            }
        }
        return balance;
    }
}
