`timescale 1ns/1ps

module tb_edu14_counter;
    reg        clk;
    reg        rst_n;
    reg        en;
    reg        load;
    reg        up;
    reg  [7:0] load_value;
    wire [7:0] count;
    wire       terminal_count;
    integer    failures;

    edu14_counter dut (
        .clk            (clk),
        .rst_n          (rst_n),
        .en             (en),
        .load           (load),
        .up             (up),
        .load_value     (load_value),
        .count          (count),
        .terminal_count (terminal_count)
    );

    initial begin
        clk = 1'b0;
        forever #5 clk = ~clk;
    end

    task check_count;
        input [7:0] expected;
        begin
            #0.1;
            if (count !== expected) begin
                $display("FAIL: expected count %02x, got %02x",
                         expected, count);
                failures = failures + 1;
            end
        end
    endtask

    initial begin
        rst_n      = 1'b0;
        en         = 1'b0;
        load       = 1'b0;
        up         = 1'b1;
        load_value = 8'h00;
        failures   = 0;

        repeat (2) @(posedge clk);
        check_count(8'h00);

        @(negedge clk);
        rst_n = 1'b1;
        load  = 1'b1;
        load_value = 8'h20;
        @(posedge clk);
        check_count(8'h20);

        @(negedge clk);
        load = 1'b0;
        en   = 1'b1;
        up   = 1'b1;
        @(posedge clk);
        check_count(8'h21);
        @(posedge clk);
        check_count(8'h22);
        @(posedge clk);
        check_count(8'h23);

        @(negedge clk);
        up = 1'b0;
        repeat (5) @(posedge clk);
        check_count(8'h1e);

        @(negedge clk);
        en         = 1'b0;
        load       = 1'b1;
        load_value = 8'hff;
        @(posedge clk);
        check_count(8'hff);
        if (terminal_count !== 1'b1) begin
            $display("FAIL: terminal_count should assert at 0xff");
            failures = failures + 1;
        end

        @(negedge clk);
        load = 1'b0;
        en   = 1'b1;
        up   = 1'b1;
        @(posedge clk);
        check_count(8'h00);
        if (terminal_count !== 1'b0) begin
            $display("FAIL: terminal_count should clear after wrap");
            failures = failures + 1;
        end

        if (failures == 0)
            $display("PASS: counter load, up/down, wrap, and terminal flag");
        else
            $display("FAIL: %0d counter errors", failures);
        $finish;
    end
endmodule
