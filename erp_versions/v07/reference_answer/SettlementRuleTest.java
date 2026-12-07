import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertThrows;

import org.junit.Test;

public class SettlementRuleTest {
    @Test
    public void checksThresholdAndRounding() {
        assertEquals(49998, SettlementRule.amount(1, 49999, 1));
        assertEquals(47500, SettlementRule.amount(1, 50000, 0));
        assertEquals(47508, SettlementRule.amount(1, 50010, 1));
    }

    @Test
    public void floorsAtZeroAndAcceptsLimits() {
        assertEquals(0, SettlementRule.amount(100, 100000, 10000000));
        assertEquals(1, SettlementRule.amount(1, 1, 0));
    }

    @Test
    public void rejectsOutOfRangeInputs() {
        assertThrows(IllegalArgumentException.class, () -> SettlementRule.amount(0, 1, 0));
        assertThrows(IllegalArgumentException.class, () -> SettlementRule.amount(101, 1, 0));
        assertThrows(IllegalArgumentException.class, () -> SettlementRule.amount(1, 0, 0));
        assertThrows(IllegalArgumentException.class, () -> SettlementRule.amount(1, 100001, 0));
        assertThrows(IllegalArgumentException.class, () -> SettlementRule.amount(1, 1, -1));
        assertThrows(IllegalArgumentException.class, () -> SettlementRule.amount(1, 1, 2));
    }
}
