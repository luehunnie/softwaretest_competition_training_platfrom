public class SettlementRule {
    public static int amount(int qty, int priceCents, int discountCents) {
        if (qty < 1 || qty > 100 || priceCents < 1 || priceCents > 100000) {
            throw new IllegalArgumentException("数量或单价超出范围");
        }
        int gross = qty * priceCents;
        if (discountCents < 0 || discountCents > gross) {
            throw new IllegalArgumentException("券额超出原额");
        }
        int tierDiscount = gross >= 50000 ? (gross * 5 + 50) / 100 : 0;
        return Math.max(0, gross - tierDiscount - discountCents);
    }
}
