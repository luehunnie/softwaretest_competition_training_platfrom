import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class MovingCostRuleTest {
    @Test
    public void halfRoundsToLowerEven() {
        assertEquals(100, MovingCostRule.averageCostCents(1, 100, 1, 101));
    }

    @Test
    public void halfRoundsToHigherEven() {
        assertEquals(102, MovingCostRule.averageCostCents(1, 101, 1, 102));
    }

    @Test
    public void weightsByQuantity() {
        assertEquals(101, MovingCostRule.averageCostCents(3, 100, 1, 103));
    }

    @Test
    public void zeroExisting() {
        assertEquals(177, MovingCostRule.averageCostCents(0, 999, 2, 177));
    }

    @Test
    public void largeCostDoesNotOverflow() {
        assertEquals(999999, MovingCostRule.averageCostCents(1000000, 1000000, 1000000, 999998));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsZeroTotalQuantity() {
        MovingCostRule.averageCostCents(0, 100, 0, 101);
    }
}
