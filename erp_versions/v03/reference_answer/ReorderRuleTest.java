import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class ReorderRuleTest {
    @Test
    public void atTarget() {
        assertEquals(0, ReorderRule.reorder(25, 10, 2, 6));
    }

    @Test
    public void oneShortOrdersAWholeCase() {
        assertEquals(6, ReorderRule.reorder(24, 10, 2, 6));
    }

    @Test
    public void roundsOddDemandAndCase() {
        assertEquals(30, ReorderRule.reorder(0, 11, 2, 6));
    }

    @Test
    public void exactCase() {
        assertEquals(7, ReorderRule.reorder(21, 11, 2, 7));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsInvalidLeadTime() {
        ReorderRule.reorder(5, 10, 0, 6);
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsInvalidPack() {
        ReorderRule.reorder(5, 10, 2, 1);
    }
}
