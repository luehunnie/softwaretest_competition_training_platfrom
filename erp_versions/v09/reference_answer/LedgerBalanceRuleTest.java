import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class LedgerBalanceRuleTest {
    @Test
    public void emptyLedger() {
        assertEquals(37L, LedgerBalanceRule.balance(37, new int[] {}));
    }

    @Test
    public void canReachZeroAndThenReceive() {
        assertEquals(10L, LedgerBalanceRule.balance(50, new int[] {-50, 0, 10}));
    }

    @Test
    public void keepsBalanceAboveIntRange() {
        assertEquals(3000000000L, LedgerBalanceRule.balance(1000000000, new int[] {1000000000, 1000000000}));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsIntermediateOverdraw() {
        LedgerBalanceRule.balance(50, new int[] {-51, 100});
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsNullLedger() {
        LedgerBalanceRule.balance(0, null);
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsInvalidMovement() {
        LedgerBalanceRule.balance(0, new int[] {1000000001});
    }
}
