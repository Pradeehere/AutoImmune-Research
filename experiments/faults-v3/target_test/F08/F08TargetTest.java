package com.autoimmune.orders;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

import org.junit.jupiter.api.Test;

/** Visible target test of faults-v3: threads that look up orders at the same moment all get their order. */
class F08TargetTest {

    private static final int THREADS = 3;
    private static final int ROUNDS = 20_000;

    private volatile OrderRepository repository;
    private volatile int round = -1;

    @Test
    void ordersAreFoundWhenTheFirstLookupsOverlap() throws Exception {
        AtomicInteger arrived = new AtomicInteger();
        AtomicInteger missing = new AtomicInteger();
        List<Thread> threads = new ArrayList<>();
        for (int t = 0; t < THREADS; t++) {
            long id = t + 1;
            Thread thread = new Thread(() -> {
                for (int r = 0; r < ROUNDS; r++) {
                    if (arrived.incrementAndGet() == THREADS) {
                        arrived.set(0);
                        repository = new OrderRepository();
                        round = r;
                    } else {
                        while (round < r) {
                            Thread.onSpinWait();
                        }
                    }
                    try {
                        if (repository.findById(id).isEmpty()) {
                            missing.incrementAndGet();
                        }
                    } catch (RuntimeException e) {
                        missing.incrementAndGet();
                    }
                }
            });
            threads.add(thread);
            thread.start();
        }
        for (Thread thread : threads) {
            thread.join();
        }
        assertEquals(0, missing.get(), "lookups that did not find an existing order");
    }
}
