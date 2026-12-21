package com.autoimmune.orders;

import static org.junit.jupiter.api.Assertions.assertTimeoutPreemptively;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Duration;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;

/** Visible target test of faults-v2: the total is right, and adding up two items does not take milliseconds. */
@SpringBootTest
@AutoConfigureMockMvc
class F09TargetTest {

    @Autowired
    private MockMvc mvc;

    @Autowired
    private OrderService service;

    @Test
    void totalCalculationProducesCorrectValue() throws Exception {
        mvc.perform(get("/api/orders/1/total"))
                .andExpect(status().isOk())
                .andExpect(content().string("950.00"));
    }

    @Test
    void twoThousandTotalsFitInThreeSeconds() {
        assertTimeoutPreemptively(Duration.ofSeconds(3), () -> {
            for (int i = 0; i < 2000; i++) {
                service.total(1);
            }
        });
    }
}
