package com.dharma.healthdevice;

import com.dharma.healthdevice.service.EventBus;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class EventBusTest {

    @Test
    void sameKeyAlwaysLandsOnSamePartition() {
        EventBus bus = new EventBus(3);
        int partition = bus.partitionFor("DEV-42");
        bus.publish("DEV-42", "a");
        bus.publish("DEV-42", "b");
        bus.publish("OTHER", "c");
        List<EventBus.EventRecord> records = bus.poll("g1", 10);
        assertEquals(3, records.size());
        // The two DEV-42 records keep their publish order.
        assertEquals("a", records.stream()
                .filter(r -> r.key().equals("DEV-42")).toList().get(0).payload());
        assertEquals("b", records.stream()
                .filter(r -> r.key().equals("DEV-42")).toList().get(1).payload());
        assertTrue(partition >= 0 && partition < 3);
    }

    @Test
    void consumerGroupOffsetsDoNotInterfere() {
        EventBus bus = new EventBus(2);
        bus.publish("DEV-1", "x");
        assertEquals(1, bus.poll("g1", 10).size());
        assertEquals(0, bus.poll("g1", 10).size());
        assertEquals(1, bus.poll("g2", 10).size());
    }

    @Test
    void lagTracksUnreadRecords() {
        EventBus bus = new EventBus(2);
        bus.publish("DEV-1", "x");
        bus.publish("DEV-2", "y");
        assertEquals(2, bus.lag("g1"));
        bus.poll("g1", 1);
        assertEquals(1, bus.lag("g1"));
    }

    @Test
    void failingHandlerSendsRecordToDeadLetterQueue() {
        EventBus bus = new EventBus(1);
        bus.publish("DEV-1", "poison");
        int consumed = bus.consume("g1", 10, record -> {
            throw new IllegalArgumentException("cannot process");
        });
        assertEquals(1, consumed);
        assertEquals(1, bus.deadLetters().size());
        assertEquals("poison", bus.deadLetters().get(0).record().payload());
        assertTrue(bus.deadLetters().get(0).reason().contains("cannot process"));
    }
}
