import java.math.BigDecimal;
import java.math.RoundingMode;

public final class MovingCostRule {
    public static int averageCostCents(int existingQty, int existingUnitCents, int receivedQty, int receivedUnitCents) {
        if (existingQty < 0 || existingQty > 1000000 || receivedQty < 0 || receivedQty > 1000000
                || existingQty + receivedQty == 0 || existingUnitCents < 1 || existingUnitCents > 1000000
                || receivedUnitCents < 1 || receivedUnitCents > 1000000) {
            throw new IllegalArgumentException();
        }
        long totalCost = (long) existingQty * existingUnitCents + (long) receivedQty * receivedUnitCents;
        return BigDecimal.valueOf(totalCost)
                .divide(BigDecimal.valueOf(existingQty + receivedQty), 0, RoundingMode.HALF_EVEN).intValueExact();
    }
}
