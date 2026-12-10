import type { ServiceConfig } from "./config.ts";
import { EventBus } from "./events.ts";
import {
  AppointmentStore,
  MemberCache,
  MemberRepository,
  MemberSearchIndex,
  PrescriptionStore,
  type Appointment,
  type Member,
  type Prescription,
} from "./store.ts";
import { HttpError } from "./middleware.ts";

/**
 * Service layer: the business rules for member digital experiences.
 * Stores are injected so tests can build a service with fresh, empty
 * stores; the event bus is how side effects (reminders, refills, audit)
 * fan out without the HTTP layer knowing about them.
 */
export class MemberService {
  private readonly members: MemberRepository;
  private readonly cache: MemberCache;
  private readonly index: MemberSearchIndex;
  private readonly bus: EventBus;
  private readonly topic: string;

  constructor(
    members: MemberRepository,
    cache: MemberCache,
    index: MemberSearchIndex,
    bus: EventBus,
    topic: string,
  ) {
    this.members = members;
    this.cache = cache;
    this.index = index;
    this.bus = bus;
    this.topic = topic;
  }

  async createMember(input: Omit<Member, "id" | "createdAt">): Promise<Member> {
    const member = this.members.create(input);
    this.index.add(member);
    this.cache.set(member.id, JSON.stringify(member));
    await this.bus.publish(this.topic, "member.created", {
      memberId: member.id,
      memberNumber: member.memberNumber,
    });
    return member;
  }

  getMember(id: string): Member {
    const cached = this.cache.get(id);
    if (cached !== undefined) return JSON.parse(cached) as Member;
    const member = this.members.findById(id);
    if (member === undefined) throw new HttpError(404, `member ${id} not found`);
    this.cache.set(id, JSON.stringify(member));
    return member;
  }

  searchMembers(query: string): Member[] {
    const ids = this.index.search(query);
    const found: Member[] = [];
    for (const id of ids) {
      const member = this.members.findById(id);
      if (member !== undefined) found.push(member);
    }
    return found;
  }
}

export class AppointmentService {
  private readonly members: MemberRepository;
  private readonly appointments: AppointmentStore;
  private readonly bus: EventBus;
  private readonly topic: string;

  constructor(
    members: MemberRepository,
    appointments: AppointmentStore,
    bus: EventBus,
    topic: string,
  ) {
    this.members = members;
    this.appointments = appointments;
    this.bus = bus;
    this.topic = topic;
  }

  async bookAppointment(input: Omit<Appointment, "id" | "status">): Promise<Appointment> {
    if (this.members.findById(input.memberId) === undefined) {
      throw new HttpError(404, `member ${input.memberId} not found`);
    }
    const clash = this.appointments.overlapping(input.memberId, input.startsAt, input.endsAt);
    if (clash.length > 0) {
      throw new HttpError(409, `member already has an appointment overlapping ${input.startsAt}`);
    }
    const appointment = this.appointments.create(input);
    await this.bus.publish(this.topic, "appointment.booked", {
      appointmentId: appointment.id,
      memberId: appointment.memberId,
      startsAt: appointment.startsAt,
    });
    return appointment;
  }

  async cancelAppointment(id: string): Promise<Appointment> {
    const appointment = this.appointments.findById(id);
    if (appointment === undefined) throw new HttpError(404, `appointment ${id} not found`);
    if (appointment.status === "cancelled") {
      throw new HttpError(409, `appointment ${id} is already cancelled`);
    }
    appointment.status = "cancelled";
    this.appointments.update(appointment);
    await this.bus.publish(this.topic, "appointment.cancelled", {
      appointmentId: appointment.id,
      memberId: appointment.memberId,
    });
    return appointment;
  }

  listForMember(memberId: string): Appointment[] {
    if (this.members.findById(memberId) === undefined) {
      throw new HttpError(404, `member ${memberId} not found`);
    }
    return this.appointments.listForMember(memberId);
  }
}

export class PrescriptionService {
  private readonly prescriptions: PrescriptionStore;
  private readonly bus: EventBus;
  private readonly topic: string;

  constructor(prescriptions: PrescriptionStore, bus: EventBus, topic: string) {
    this.prescriptions = prescriptions;
    this.bus = bus;
    this.topic = topic;
  }

  async requestRefill(prescriptionId: string, quantity: number): Promise<Prescription> {
    const prescription = this.prescriptions.findById(prescriptionId);
    if (prescription === undefined) {
      throw new HttpError(404, `prescription ${prescriptionId} not found`);
    }
    if (prescription.refillsRemaining <= 0) {
      prescription.refills.push({
        requestedAt: new Date().toISOString(),
        quantity,
        status: "denied",
      });
      throw new HttpError(409, `prescription ${prescriptionId} has no refills remaining`);
    }
    if (quantity > prescription.daysSupply) {
      prescription.refills.push({
        requestedAt: new Date().toISOString(),
        quantity,
        status: "denied",
      });
      throw new HttpError(422, `quantity ${quantity} exceeds the ${prescription.daysSupply}-day supply`);
    }
    prescription.refillsRemaining -= 1;
    prescription.refills.push({
      requestedAt: new Date().toISOString(),
      quantity,
      status: "requested",
    });
    await this.bus.publish(this.topic, "prescription.refill_requested", {
      prescriptionId: prescription.id,
      memberId: prescription.memberId,
      quantity,
    });
    return prescription;
  }
}

export interface ServiceContext {
  config: ServiceConfig;
  bus: EventBus;
  members: MemberRepository;
  appointments: AppointmentStore;
  prescriptions: PrescriptionStore;
  cache: MemberCache;
  index: MemberSearchIndex;
  memberService: MemberService;
  appointmentService: AppointmentService;
  prescriptionService: PrescriptionService;
}

export function createServices(config: ServiceConfig): ServiceContext {
  const bus = new EventBus();
  const members = new MemberRepository();
  const appointments = new AppointmentStore();
  const prescriptions = new PrescriptionStore();
  const cache = new MemberCache(config.cacheTtlSeconds);
  const index = new MemberSearchIndex();
  const topic = config.pubsubTopic;
  return {
    config,
    bus,
    members,
    appointments,
    prescriptions,
    cache,
    index,
    memberService: new MemberService(members, cache, index, bus, topic),
    appointmentService: new AppointmentService(members, appointments, bus, topic),
    prescriptionService: new PrescriptionService(prescriptions, bus, topic),
  };
}
