import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class FreightRuleTest {
    @Test
    public void lastGramOfBaseRate() {
        assertEquals(600, FreightRule.fee(1000, 1, false));
    }

    @Test
    public void firstExtraGram() {
        assertEquals(780, FreightRule.fee(1001, 1, false));
    }

    @Test
    public void exactExtraUnitWithSurcharge() {
        assertEquals(1580, FreightRule.fee(1500, 2, true));
    }

    @Test
    public void startsSecondExtraUnit() {
        assertEquals(1460, FreightRule.fee(1501, 3, false));
    }

    @Test
    public void maxWeight() {
        assertEquals(12090, FreightRule.fee(30000, 3, true));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsTooHeavy() {
        FreightRule.fee(30001, 3, false);
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsUnknownZone() {
        FreightRule.fee(500, 4, false);
    }
}
