"""Runs the simulator on sample input data and prints the metrics as CSV."""
from simulation import Simulation
from metrics import print_metrics_csv_header, print_metrics_csv_row, print_final_individual_delivery_time

simulation = Simulation(low_priority_tokens_threshold=4)
simulation.add_devices_from_file("data/devices/devices_generated.json", "data/messages/messages_generated.json")

step_duration = 60000  # ms
steps_count = 1440
packets_received_per_step = 5  # packets each device receives (and acknowledges) per step
metrics_every_step = 10

print_metrics_csv_header(simulation)

current_time = 0
for step in range(1, steps_count):
    simulation.admit_scheduled_messages(current_time)
    simulation.exchange_messages(current_time, step_duration)
    current_time += step_duration
    simulation.receive_and_acknowledge(current_time, packets_received_per_step)
    simulation.update_energy_metrics(current_time)
    simulation.move_all(step_duration)

    if step % metrics_every_step == 0:
        print_metrics_csv_row(simulation, current_time)

print_final_individual_delivery_time(simulation)
